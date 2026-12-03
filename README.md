# TranXuanTruong · ScheduleLab · LAB 19

**Sinh và lọc dataset lịch học bằng model local và verifier xác định.** Trần Xuân Truờng · MSSV **2A202603617** · Lớp **L3A** · Nhóm một người. [TEAM](TEAM.md) · [Đề gốc](docs/LAB_INSTRUCTIONS.md) · [Rubric](RUBRIC.md).

## Environment và verifier

Xếp 3/4/6 môn vào 2 phòng, 3 ca. Environment có `reset(seed)`, `step(action)` và trajectory. Verifier parse JSON chặt, replay rồi kiểm độc lập: đủ mỗi môn một lần, ID hợp lệ, phòng đủ chỗ, đúng ca môn/giảng viên, không trùng phòng/giảng viên. Solver chỉ kiểm task có lời giải; đáp án không gửi cho model.

## Kết quả cải tiến local

Đối chiếu khóa trước trên 12 task mới, seed 200–211, cùng prompt/schema/seed lấy mẫu; temperature 0.8, top_p 0.95, tối đa 400 token. **Có JSON schema và action mask cục bộ**, model vẫn phải tự tránh xung đột toàn cục. Verifier giữ nguyên.

| Phương pháp | Phản hồi PASS | Task giải được trong tối đa 3 phản hồi |
|---|---:|---:|
| Qwen2.5 0.5B Q4_K_M, độc lập | 7/36 — 19,44% | 5/12 — 41,67% |
| Qwen2.5 1.5B Q4_K_M, độc lập | **16/36 — 44,44%** | **8/12 — 66,67%** |
| 1.5B + tối đa 2 lượt sửa từ verifier | Không so trực tiếp tỉ lệ phản hồi | 7/12 — 58,33% |

Feedback dùng lại chính xác 12 phản hồi đầu của 1.5B, phát sinh 11 request sửa và chỉ sửa thành công 1/6 task sai đầu tiên. Nó chưa vượt sampling độc lập. Một request 1.5B bị ngưỡng RAM dừng rồi thử lại; có ba phản hồi được lưu/task nhưng ngân sách request bắt đầu không khớp tuyệt đối. [Báo cáo đối chiếu](reports/upgrade/comparison.json) · [Phân tích phương pháp](docs/MODEL_UPGRADE.md).

## Dataset và kiểm chứng

Dataset 1.5B gộp sampling/repair có **13 lịch hợp lệ không trùng**, lưu tại [accepted](data/upgrade/accepted.jsonl), [mẫu loại và lý do](data/upgrade/rejected.jsonl), [SFT export](data/upgrade/sft.jsonl). Có **5 cặp preference** từ tập phát triển cũ. Task nâng cấp được giữ riêng cho đánh giá, không gộp vào export huấn luyện phát triển. Dedupe theo task và lịch, không theo thứ tự action.

**50 tests PASS**, 22 ca chống lách bị chặn và control đúng PASS. Oracle viết riêng đối chiếu **2.576 ca**, không thấy nhầm PASS/FAIL trong tập đã kiểm; không tuyên bố chính xác tuyệt đối. [Verification](reports/verification.json) · [Oracle](reports/planner/independent_oracle.json).

Ví dụ thử lừa: output tự khai `success=true`, JSON có key trùng hoặc lịch thiếu môn đều bị từ chối; lịch trùng phòng bị chặn khi replay. Cả 22 ca tấn công đã thử đều bị chặn, chưa tìm thấy ca lọt trong bộ này. [Input và kết quả red team](reports/redteam.json).

```powershell
python scripts/verify_all.py
python -m src.demo --data-dir data/upgrade
```

Kiểm tra offline, không cần model/Internet. `python scripts/run_upgrade.py` kiểm lại dữ liệu hoàn tất hoặc tiếp tục pipeline còn dở; tải model khi cần và chạy lần lượt, có giám sát RAM, tự tắt. [RUNBOOK](docs/RUNBOOK.md).

## Lịch sử và giới hạn

Thử thêm 3B trên GPU, cùng backend và tập mới seed 300–311: 1.5B đạt 12/36 PASS (33,33%), 3B đạt 14/36 (38,89%); cả hai giải được 5/12 task. Trên tập riêng seed 400–411, quy trình 3B lập bản nháp rồi sinh/sửa lịch giải được 4/12 task, bằng lấy mẫu độc lập và tốn nhiều token hơn. Các thử nghiệm mới chưa chứng minh cải thiện mạnh hơn mốc 44,44%; không so trực tiếp tỉ lệ trên các tập task khác nhau. [Thử nghiệm 3B và bản nháp](docs/MODEL3_AND_PLANNING.md).

Giữ nguyên mọi lần thử, gồm CPU 3B dừng vì RAM thấp. Có 388 record đã lưu: 373 phản hồi lịch ứng viên, 12 bản nháp và 3 lỗi request; hai request dở dang được hạch toán riêng. Baseline ngẫu nhiên lưu tách biệt. [Nhật ký](docs/EXPERIMENTS.md).

Chưa train/fine-tune hoặc đo lợi ích sau train. Hard vẫn chưa có PASS trong các đợt đối chiếu mới; chưa kết luận tổng quát từ tập nhỏ. Task giả, chưa có xung đột sinh viên hoặc tối ưu lịch. Feedback và bản nháp chưa tăng số task giải được so với sampling độc lập. Model đã tắt; số đo tài nguyên từng phiên được giữ trong báo cáo.

**Thực hiện:** Trần Xuân Truờng phụ trách toàn bộ bài lab. **Codex** hỗ trợ đọc tài liệu, lập kế hoạch, triển khai/chỉnh sửa code, chạy thử, kiểm thử và tài liệu. [Thiết kế](docs/IMPLEMENTATION.md) · [Nguồn/license](docs/RUNBOOK.md#nguồn-và-license).
