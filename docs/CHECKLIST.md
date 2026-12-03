# Đối chiếu yêu cầu và kết quả thực hiện

## Điều kiện đã kiểm tra

- Có Python 3.14.6 và thư viện chuẩn; không thêm thư viện Python bên ngoài.
- Đã tải model chính thức và runtime portable trong `.runtime`, ghim revision và lưu hash.
- Đã gọi model thật, lưu raw từng lượt; không dùng mock hoặc lời giải tham chiếu làm dataset.
- Đã chuyển pipeline sang 2 luồng, context/batch nhỏ, có monitor RAM và tắt server sau chạy.
- Bộ bài gồm code, dataset, báo cáo và gói ZIP; tài liệu rubric/guide gốc được bảo toàn.

## Thứ tự thực hiện và bằng chứng

| Bước | Việc thực hiện | Bằng chứng hoàn thành |
|---|---|---|
| 1. Task | Schema task, dữ liệu giả và seed tái lập | `src/environment.py`; test deterministic |
| 2. Khả năng giải | Witness ẩn và solver backtracking độc lập | Test 100 seed; không lộ witness trong prompt |
| 3. Environment | Reset, action, step, state và trajectory | `ScheduleEnv`; action sai không sửa state |
| 4. Verifier | Parse chặt, replay, kiểm cuối độc lập | Tests và `reports/redteam.json` |
| 5. Thử lừa | 22 ca tấn công + positive control | Cả 22 bị chặn đúng lý do; control PASS |
| 6. Hiệu chỉnh | Giữ pilot lỗi và thử schema/mask | `docs/EXPERIMENTS.md`, dữ liệu từng lần chạy |
| 7. Sinh thật | Model local, 12 task × 3 lượt | `data/raw.jsonl` và manifest |
| 8. Lọc | Chấm lại rồi dedupe theo task/lịch | 10 PASS, 2 trùng, 8 mẫu giữ, 28 mẫu loại |
| 9. Đếm lại | Audit raw/metadata/export/summary | `python scripts/verify_all.py` |
| 10. Bàn giao | README, TEAM, giải thích, ZIP | Các file trong repo; ZIP có manifest hash |
| 11. Kiểm tra độc lập | Bộ chấm riêng không import verifier/environment | 2.427 ca, 0 false acceptance/rejection; test phát hiện grader cố ý luôn PASS |
| 12. Task mới | Khóa config trước, seed 100–111, không đổi sau khi xem kết quả | 36 lượt thật; 8 PASS/28 FAIL; không rò task vào export huấn luyện |
| 13. Phân tích mở rộng | So sánh mask có đối chiếu, baseline, độ đa dạng và preference pairs | `reports/evaluation.json`, 2.400 baseline không phải LLM, 5 cặp preference |
| 14. Nâng model | 0.5B và 1.5B local, cùng prompt/schema/task/seed, giữ nguyên verifier | Trên 36 phản hồi: 7 PASS so với 16 PASS; 13 lịch 1.5B không trùng |
| 15. Feedback | Tối đa hai lần sửa dựa vào lỗi, dừng khi PASS, không dùng đáp án solver | 12 episode; 11 request sửa mới; 7/12 task giải được; replay parent/prompt/seed |
| 16. Hạch toán gián đoạn | Lưu phiên bị giới hạn RAM và request dở dang | 83 record nâng cấp đã lưu, một request gián đoạn ghi riêng; không khẳng định ngân sách request khớp tuyệt đối |
| 17. Đối chiếu GPU | Cùng backend/task/prompt/schema/seed cho 1.5B và 3B | 12/36 và 14/36 PASS; cùng giải được 5/12 task; `reports/gpu_study/comparison.json` |
| 18. Bản nháp/sửa | Khóa trước tập mới, tính cả lượt nháp vào chi phí | 4/12 task, bằng sampling; 34 request gồm 12 nháp và 22 lịch; `reports/planner/comparison.json` |
| 19. Kiểm cuối | Giữ CPU 3B dừng dở; kiểm cả phương pháp không cải thiện | 50 tests PASS, 2.576 ca oracle không sai khác; không đổi verifier để tăng PASS |

## Đối chiếu rubric

| Tiêu chí | Đáp ứng | Giới hạn cần nói |
|---|---|---|
| Verifier kiểm được đúng/sai | Chấm ràng buộc bằng code; có oracle kiểm độc lập | Chỉ cho miền task đã mô tả |
| Tự thử lừa | 22 ca, lưu input và kết quả cụ thể | Không chứng minh không còn exploit |
| Số liệu trung thực | Audit 388 record; đếm riêng 12 bản nháp, baseline, lượt đầu tái sử dụng và request gián đoạn | Các trial dừng dở được đánh dấu; hai request dở dang được ghi riêng |
| Ý tưởng và giới hạn | Task mới khóa trước; nâng model, baseline, độ đa dạng và feedback tính lại được | Mask có hỗ trợ; feedback chưa vượt sampling độc lập; chưa train; hard vẫn khó |

## Thông tin bộ bài nộp

- Nhóm: `TranXuanTruong`; lớp: `L3A`; một thành viên.
- Họ tên: Trần Xuân Truờng; MSSV: `2A202603617`.
- Phân công: toàn bộ environment, verifier, dataset, đánh giá và báo cáo.
- Công cụ hỗ trợ: Codex; phạm vi sử dụng được khai báo trong `TEAM.md`.
- Nơi nộp chính: [repository GitHub của nhóm](https://github.com/XuanTruong28/K5-L3A-Track3-DAY19-TranXuanTruong-SyntheticDatasetLab), nhánh `main`; có code, dataset, README, TEAM và báo cáo/bằng chứng.
- ZIP tạo lại bằng `python scripts/package_submission.py`: `dist/TranXuanTruong-L3A-Lab19.zip`. `dist/` chỉ nằm trên máy, không có sẵn trong GitHub; danh mục SHA-256 được lưu trong `reports/submission_manifest.json`.
- Kiểm tra chấp nhận: `python scripts/verify_all.py`; kiểm tra gói: CRC, SHA-256 và chạy offline sau giải nén.
