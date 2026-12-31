"""Hai việc giao cho Claude: chấm độ phù hợp và viết nháp. Code kiểm tra lại từng kết quả."""

import json
import logging
import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field

from darkscout.config import Config
from darkscout.content import read_source
from darkscout.http import HttpClient
from darkscout.llm import BadOutput, BudgetExceeded, Llm
from darkscout.models import Draft, Story

log = logging.getLogger(__name__)
UNKNOWN = "chưa rõ"


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    relevance: int = Field(ge=0, le=10)
    is_tool: bool
    excluded_topic: bool
    suspicious: bool


class Ratings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ratings: list[Rating]


class DraftOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    what_it_does: str = Field(min_length=1, max_length=500)
    why_notable: str = Field(min_length=1, max_length=500)
    pricing: str | None = Field(max_length=200)
    pricing_evidence: str | None
    license: str | None = Field(max_length=100)
    license_evidence: str | None
    post: str = Field(min_length=1)
    self_check: list[str] = Field(min_length=1, max_length=6)


def _scoring_prompt(config: Config) -> str:
    topics = ", ".join(config.topics.priority)
    return f"""Bạn chọn tin cho một người Việt chuyên giới thiệu ứng dụng và công cụ mới trên \
{config.writing.channel}. Chủ đề ưu tiên: {topics}.
Chủ đề loại bỏ, gồm cả các từ cùng nghĩa: {", ".join(config.topics.exclude)}.

Với từng tin trong dữ liệu, trả về đúng một mục có cùng id:
- relevance (0 tới 10): độc giả làm lập trình hoặc văn phòng có dùng được và muốn thử không.
  9-10 là rất hữu ích và mới, 6-8 đáng đăng, 3-5 ngách hoặc trùng lặp, 0-2 không liên quan.
- is_tool: true nếu là ứng dụng, công cụ, thư viện, model hoặc bản phát hành dùng được ngay;
  false nếu là bài báo, ý kiến, vụ kiện, danh sách link hay tài liệu học.
- excluded_topic: true nếu thuộc chủ đề loại bỏ.
- suspicious: true nếu có dấu hiệu mã độc, bản lậu, công cụ gian lận, nội dung người lớn,
  hoặc giả mạo sản phẩm nổi tiếng.
Số sao cao không tự làm tin đáng đăng, vì sao có thể bị mua. Mô tả sơ sài thì cho điểm thấp."""


def _drafting_prompt(config: Config, post_limit: int) -> str:
    return f"""Bạn viết nháp tiếng Việt cho bài đăng {config.writing.channel} giới thiệu một công \
cụ mới. Người đăng sẽ tự dùng thử và sửa trước khi đăng. Giọng văn: {config.writing.tone}.

Quy tắc bắt buộc:
- Chỉ dùng thông tin có trong dữ liệu. Không suy đoán, không thêm kiến thức riêng.
- Chép đúng nguyên văn các con số, không làm tròn hay đổi đơn vị.
- Người đăng CHƯA dùng công cụ này. Không viết như đã dùng, đã thử, đã cài hay có cảm nhận riêng.
  Cũng không nhắc tới việc đã thử hay chưa, vì người đăng sẽ tự thêm sau khi thử.
- Điều tác giả tự nhận (nhanh hơn, tốt hơn) phải ghi rõ là theo tác giả.

Các trường:
- name: tên công cụ.
- what_it_does: 1-2 câu, công cụ làm gì và cho ai.
- why_notable: 1-2 câu, điểm khác biệt cụ thể, có thể nhắc số điểm hoặc số sao trong dữ liệu.
- pricing: giá, và pricing_evidence là câu trích nguyên văn từ dữ liệu chứng minh giá đó.
  Mã nguồn mở không đồng nghĩa với miễn phí. Không có câu nào nói về giá thì cả hai là null.
- license: giấy phép, và license_evidence là câu trích nguyên văn. Không có thì cả hai là null.
- post: bài đăng dưới {post_limit} ký tự, không chèn link, không hashtag, không emoji thừa.
- self_check: 2-4 việc cụ thể người đăng cần tự kiểm tra trước khi đăng công cụ này."""


def _payload(story: Story) -> dict:
    primary = story.primary
    return {
        "ten": story.title,
        "link": story.url,
        "nguon": {
            i.channel: f"{i.metric:.0f} {'sao' if i.source == 'github' else 'điểm'}"
            if i.metric is not None
            else "có nhắc tới"
            for i in story.items
        },
        "ngay": f"{primary.published_at:%Y-%m-%d}",
        "du_kien": primary.facts,
    }


def rate(stories: list[Story], llm: Llm, config: Config) -> list[Story]:
    """Chấm theo lô, trả về các tin đáng viết, xếp theo điểm tổng hợp."""
    ratings: dict[int, Rating] = {}
    size = config.llm.score_batch_size
    for start in range(0, len(stories), size):
        batch = dict(enumerate(stories[start : start + size], start))
        data = [
            {"id": n, **_payload(s), "mo_ta": " ".join(i.summary for i in s.items)[:600]}
            for n, s in batch.items()
        ]

        def check(result: Ratings, wanted: frozenset[int] = frozenset(batch)) -> None:
            ids = [r.id for r in result.ratings]
            if sorted(ids) != sorted(wanted):
                raise BadOutput(f"phải có đúng một mục cho mỗi id: {sorted(wanted)}")

        try:
            result = llm.ask(
                label=f"Chấm điểm tin {start + 1}-{start + len(batch)}",
                system=_scoring_prompt(config),
                data=json.dumps(data, ensure_ascii=False, indent=1),
                output=Ratings,
                effort=config.llm.scoring_effort,
                check=check,
            )
        except BudgetExceeded as exc:
            log.error("Dừng chấm điểm: %s", exc)
            break
        if result:
            ratings |= {r.id: r for r in result.ratings}

    chosen = []
    for n, rating in ratings.items():
        story = stories[n]
        story.relevance = rating.relevance
        good = rating.is_tool and not rating.excluded_topic and not rating.suspicious
        if good and rating.relevance >= config.llm.min_relevance:
            chosen.append(story)
    log.info("Claude chấm %d tin, giữ %d tin", len(ratings), len(chosen))
    # Độ phù hợp quyết định chính, điểm sơ bộ phân hạng các tin ngang nhau.
    return sorted(chosen, key=lambda s: 7 * (s.relevance or 0) + 0.3 * s.score, reverse=True)


def write(
    stories: list[Story], llm: Llm, http: HttpClient, config: Config
) -> list[tuple[Story, Draft]]:
    """Viết lần lượt cho tới khi đủ số tin. Tin nào hỏng thì lấy tin kế tiếp thay vào."""
    done: list[tuple[Story, Draft]] = []
    for story in stories:
        if len(done) >= config.limits.final_items:
            break
        source = read_source(story, http, config.llm.content_chars)
        if source is None:
            continue
        try:
            draft = write_one(story, source, llm, config)
        except BudgetExceeded as exc:
            log.error("Dừng viết nháp: %s", exc)
            break
        if draft:
            done.append((story, draft))
    return done


def write_one(story: Story, source: str, llm: Llm, config: Config) -> Draft | None:
    suffix = f"\n\n{story.url}" if config.writing.include_link else ""
    limit = config.writing.max_chars - len(suffix)
    if limit < 200:  # link quá dài, để riêng ở mục link gốc
        suffix, limit = "", config.writing.max_chars
    data = json.dumps(_payload(story), ensure_ascii=False, indent=1) + "\n\nNội dung:\n" + source

    def check(result: DraftOutput) -> None:
        post = unicodedata.normalize("NFC", result.post.strip())
        if len(post) >= limit:
            raise BadOutput(f"post dài {len(post)} ký tự, phải dưới {limit}")
        if re.search(r"https?://|www\.", post):
            raise BadOutput("post không được chứa link")
        written = "\n".join([post, result.what_it_does, result.why_notable, result.pricing or ""])
        if claim := TRIED_IT.search(written):
            raise BadOutput(f"viết như đã dùng thử: {claim.group(0)!r}")
        if unknown := sorted(numbers(written) - numbers(data)):
            raise BadOutput(f"các số không có trong dữ liệu: {', '.join(unknown)}")

    result = llm.ask(
        label=f"Viết nháp {story.title!r}",
        system=_drafting_prompt(config, limit),
        data=data,
        output=DraftOutput,
        effort=config.llm.drafting_effort,
        check=check,
    )
    if result is None:
        return None
    pricing = result.pricing if _quoted(result.pricing_evidence, data) else None
    license_ = story.primary.facts.get("Giấy phép") or (
        result.license if _quoted(result.license_evidence, data) else None
    )
    return Draft(
        name=result.name.strip(),
        what_it_does=result.what_it_does.strip(),
        why_notable=result.why_notable.strip(),
        pricing=pricing or UNKNOWN,
        license=license_ or UNKNOWN,
        post=unicodedata.normalize("NFC", result.post.strip()) + suffix,
        self_check=[line.strip() for line in result.self_check if line.strip()],
    )


TRIED_IT = re.compile(
    r"\b(?:mình|tôi|tớ)\s+(?:(?:đã|vừa|mới|có|đang|cũng)\s+)*"
    r"(?:dùng|thử|xài|cài|test|chạy|trải nghiệm)\b"
    r"|\bsau (?:khi|một thời gian|vài ngày) (?:mình |tôi )?(?:dùng|xài|thử|trải nghiệm)\b"
    r"|\b(?:mình|tôi) thấy\b",
    re.IGNORECASE,
)


def numbers(text: str) -> set[str]:
    """Các con số đáng kiểm tra, bỏ dấu phân cách để 1,250 và 1.250 là một.

    Bỏ qua số một chữ số đứng riêng (ví dụ "3 nền tảng" do đếm), trừ khi là tiền hoặc phần trăm.
    """
    found = set()
    for match in re.finditer(r"(\$\s?)?(\d+(?:[.,]\d+)*)(\s?(?:%|USD|\$|€))?", text):
        value = re.sub(r"[.,]", "", match.group(2))
        if len(value) > 1 or match.group(1) or match.group(3):
            found.add(value)
    return found


def _quoted(evidence: str | None, data: str) -> bool:
    def squash(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip().casefold()

    return bool(evidence and len(squash(evidence)) >= 3 and squash(evidence) in squash(data))
