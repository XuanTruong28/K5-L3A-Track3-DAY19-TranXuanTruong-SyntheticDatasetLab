# Nhật ký thí nghiệm và dữ liệu thực tế

Mọi số dưới đây được tính từ output đã lưu. Không dùng lời giải backtracking, test fixture hoặc ca red team để bổ sung vào số mẫu model. Raw chứa timestamp UTC của từng request; không gán chúng thành thời gian diễn ra buổi học.

## Các lần chạy được giữ lại

| Lần chạy | Phương pháp | Số lượt đã lưu / dự kiến | Lỗi gọi | PASS | FAIL | Giữ sau dedupe |
|---|---|---:|---:|---:|---:|---:|
| Pilot | JSON mode, chưa ép số action | 50 / 54 | 0 | 0 | 50 | 0 |
| Schema probe | Thử schema chưa tương thích runtime | 3 / 36 | 3 | 0 | 0 | 0 |
| Unmasked | Schema ép cấu trúc/ID/thứ tự môn | 36 / 36 | 0 | 0 | 36 | 0 |
| **Main** | Schema + action mask cục bộ | **36 / 36** | **0** | **10** | **26** | **8** |
| **Held-out** | Cấu hình Main khóa trước, task seed 100–111 | **36 / 36** | **0** | **8** | **28** | **8** |

Tổng lịch sử: 161 lượt gọi đã lưu, 158 phản hồi model và 3 lỗi request. Không gộp năm lần chạy thành một pass rate chung. Dataset phát triển là 8 lịch khác nhau của Main; thêm 8 lịch giữ riêng để đánh giá. 2.400 mẫu baseline ngẫu nhiên không phải output LLM và không nằm trong các số gọi model này.

Sau các đợt trên, thí nghiệm nâng model bổ sung 83 record: 36 phản hồi 0.5B, 36 phản hồi 1.5B và 11 phản hồi sửa mới. Tổng cộng có 244 record đã lưu (241 phản hồi và 3 lỗi request). Một request 1.5B bị gián đoạn trước khi lưu được ghi riêng, không được tạo output hoặc verdict giả. Có thêm 1.200 mẫu baseline ngẫu nhiên; các baseline vẫn tách khỏi số mẫu LLM. Kết quả và giới hạn ngân sách trong [MODEL_UPGRADE.md](MODEL_UPGRADE.md).

- Pilot: [raw](../data/pilot/raw.jsonl), [manifest](../data/pilot/raw.manifest.json), [summary](../reports/pilot_summary.json), [audit](../reports/pilot_audit.json). Thí nghiệm tạm dừng sau 50 lượt để điều chỉnh sử dụng tài nguyên; 4 lượt chưa sinh. Lần chạy này được ghi nhận là chưa hoàn tất.
- Schema probe: [raw](../data/schema_probe/raw.jsonl), [summary](../reports/schema_probe_summary.json), [audit](../reports/schema_probe_audit.json). Runtime từ chối `items: false`; sửa schema bằng cách bỏ keyword đó và giữ `prefixItems`, `minItems`, `maxItems`. Ba lỗi này không phải FAIL của model. 33 lượt còn lại không chạy.
- Unmasked: [raw](../data/unmasked/raw.jsonl), [summary](../reports/unmasked_summary.json), [audit](../reports/unmasked_audit.json). Dù đúng cấu trúc, model vẫn sai sức chứa, ca rảnh và xung đột. Đã kiểm lại task bằng solver; không đổ nguyên nhân cho task vô nghiệm.
- Main: [raw](../data/raw.jsonl), [manifest](../data/raw.manifest.json), [summary](../reports/summary.json), [audit](../reports/audit.json). Chạy đủ 12 seed, mỗi seed 3 lượt. Action masking chỉ lọc các lựa chọn không hợp lệ cục bộ, không dùng solver để quyết định lịch hoàn chỉnh.
- Held-out: [raw](../data/heldout/raw.jsonl), [summary](../reports/heldout/summary.json), [audit](../reports/heldout/audit.json). Config và 12 seed đã khóa trong [evaluation_plan.json](../reports/evaluation_plan.json) trước thời điểm mọi request. Không thay cấu hình dựa trên kết quả này. [Phân tích](EVALUATION.md).

## Thử nghiệm bổ sung: 3B và quy trình bản nháp

| Lần chạy | Record đã lưu | PASS lịch ứng viên | Task giải được |
|---|---:|---:|---:|
| CPU 3B, dừng vì RAM thấp | 2/36 | 0/2; không ước lượng độ chính xác | Chưa hoàn tất |
| GPU 1.5B, seed 300–311 | 36 | 12/36 | 5/12 |
| GPU 3B, seed 300–311 | 36 | 14/36 | 5/12 |
| GPU 3B độc lập, seed 400–411 | 36 | 12/36 | 4/12 |
| GPU 3B bản nháp/sửa, seed 400–411 | 34: 12 nháp + 22 lịch | 4/22; không so trực tiếp với sampling | 4/12 |

Sau các đợt này có **388 record** đã lưu: 373 phản hồi lịch ứng viên, 12 bản nháp và 3 lỗi request. Hai request chưa lưu được phản hồi do gián đoạn (1.5B CPU và 3B CPU) có bằng chứng riêng. Bản nháp được tính vào chi phí, không được gán nhãn PASS hoặc tính thành lịch ứng viên. Các lịch đánh giá mới được giữ riêng khỏi dữ liệu huấn luyện phát triển.

Đối chiếu GPU có cùng task, prompt, schema, sampling seed và backend giữa hai kích thước model. Workflow bản nháp có tối đa ba request/task, dừng khi PASS; giới hạn token bản nháp khác lượt sinh lịch nên không phải ngân sách token bằng nhau. Hai thí nghiệm mới chưa chứng minh cải thiện mạnh hơn kết quả 1.5B trước đó; không so trực tiếp tỉ lệ giữa các tập seed khác nhau. [Phương pháp, tài nguyên và kết quả](MODEL3_AND_PLANNING.md).

## Diễn giải kết quả Main

10/36 phản hồi PASS, tức 27,78%. Hai lịch PASS lặp lại trong cùng task bị loại, còn 8 mẫu trong `accepted.jsonl` và `sft.jsonl`. File `rejected.jsonl` có 28 record: 26 FAIL thật và 2 PASS bị loại vì duplicate.

- Easy (3 môn): 5 PASS, 7 FAIL.
- Medium (4 môn): 5 PASS, 7 FAIL.
- Hard (6 môn): 0 PASS, 12 FAIL.
- Có 3 task vừa PASS vừa FAIL; 7 task không có PASS; 2 task toàn PASS trong ba lượt đã quan sát.
- 23 FAIL do trùng phòng, 3 FAIL do trùng giảng viên. Đây là lý do sai đầu tiên verifier gặp, không phải số lượng tất cả vi phạm trong mỗi lịch.

Không kết luận action masking làm model thông minh hơn: nó thu hẹp miền đáp án và bảo đảm một số ràng buộc bằng code. Pilot khác giới hạn token/tài nguyên nên không dùng làm đối chứng. Sau khi đối chiếu manifest, riêng Unmasked và Main có cùng task/prompt/seed và tham số lấy mẫu, chỉ khác mask trong schema; 36 cặp có 10 FAIL→PASS và 26 FAIL→FAIL. Đây là bằng chứng về hỗ trợ constrained decoding trên tập nhỏ, không phải cải thiện model không hỗ trợ.

## Tài nguyên

Main dùng model 491.400.032 byte, CPU 2 luồng, context 2048, batch 64, một request đồng thời. [resource_usage.json](../reports/resource_usage.json) ghi working set model cao nhất quan sát được 577,55 MB và RAM trống thấp nhất 6302,81 MB, lấy mẫu khoảng một giây. Đây là working set của process model, không phải tổng RAM hệ thống hay tổng VS Code. Tổng thời gian các request là 111,3523 giây, không gồm toàn bộ tải model/kiểm thử/soạn tài liệu.

Runner đã dừng model sau khi hoàn tất. Việc kiểm lại số liệu và trình bày demo dùng output đã lưu, không cần giữ model trong RAM.

## Phần chưa làm

Đã đánh giá generator trên task seed mới, có phân tích baseline/độ đa dạng, 5 cặp preference, nâng model local và vòng sửa theo feedback; chưa train SFT/DPO/RL hoặc đo cải thiện sau train. Dataset nhỏ, cùng một miền task, không đại diện lịch học thực tế. Các kiểm tra exploit là hữu hạn. Thành viên và công cụ hỗ trợ được khai báo trong `TEAM.md`.
