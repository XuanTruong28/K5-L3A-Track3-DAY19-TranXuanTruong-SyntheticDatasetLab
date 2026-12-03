# Nâng model local và sửa lịch theo phản hồi verifier

Báo cáo này chỉ trình bày giai đoạn đối chiếu CPU 0.5B/1.5B và feedback trên seed 200–211. Các giai đoạn GPU 3B và bản nháp nằm trong [MODEL3_AND_PLANNING.md](MODEL3_AND_PLANNING.md); số liệu kiểm cuối tổng hợp trong [README](../README.md).

## Thiết kế thí nghiệm

[Plan](../reports/upgrade/plan.json) được khóa trước mọi phản hồi nâng cấp: 12 task seed 200–211, không trùng các task đã dùng. Hai model Qwen2.5-0.5B và Qwen2.5-1.5B đều ở dạng GGUF Q4_K_M; cùng llama.cpp b12939 CPU, prompt, schema, task, sampling seed, temperature 0.8, top_p 0.95, max_tokens 400. Mỗi phương pháp sinh độc lập giữ ba phản hồi/task. Hash của environment, verifier và oracle được giữ nguyên.

Phương pháp feedback bắt đầu từ đúng phản hồi `a0` của model 1.5B, không chọn phản hồi tốt nhất sau khi quan sát. Với phản hồi sai, model nhận mã lỗi, bước sai, action gây lỗi và state trước lỗi rồi trả toàn bộ lịch mới. Không cung cấp lời giải solver hoặc tự sửa lịch bằng thuật toán. Giới hạn hai lần sửa, dừng ngay khi PASS. Prompt chỉ giữ task gốc, phản hồi sai gần nhất và diagnostic để hạn chế context.

## Kết quả trên cùng task

| Chỉ số | 0.5B độc lập | 1.5B độc lập | 1.5B feedback |
|---|---:|---:|---:|
| Task | 12 | 12 | 12 |
| PASS ngay lượt đầu | 2/12 | 6/12 | Cùng 6 phản hồi PASS ban đầu của 1.5B |
| Phản hồi độc lập PASS | 7/36 (19,44%) | 16/36 (44,44%) | Không áp dụng |
| Task có PASS trong tối đa 3 phản hồi | 5/12 (41,67%) | 8/12 (66,67%) | 7/12 (58,33%) |
| Số phản hồi mới được lưu | 36 | 36 | 11 |
| Số lượt logic gồm phản hồi đầu dùng lại | 36 | 36 | 23 |

1.5B tăng 25 điểm phần trăm về tỉ lệ PASS/phản hồi so với 0.5B trên tập này. Feedback sửa được một trong sáu task sai đầu tiên; không vượt sampling độc lập 1.5B. Hai tỉ lệ PASS/phản hồi và thành công/task là các đại lượng khác nhau, không được thay thế cho nhau.

Phân tầng: 0.5B đạt easy 3/12, medium 4/12, hard 0/12; 1.5B đạt easy 7/12, medium 9/12, hard 0/12. Phương pháp mạnh hơn vẫn chưa giải tốt các task sáu môn.

## Baseline và dữ liệu giữ lại

Baseline Python chọn đều các action hợp lệ cục bộ, không tránh xung đột toàn cục. Với 100 lượt/task, nó đạt 315/1200 = 26,25%; xác suất trung bình chính xác theo đếm lịch hợp lệ là khoảng 24,47%. Trong 36 lượt đầu cùng ngân sách số phản hồi, baseline đạt 5 PASS; model 1.5B đạt 16 PASS. Đây là so sánh quan sát trên tập nhỏ, chưa chứng minh ưu thế tổng quát hoặc hiệu quả sau training.

Gộp 36 phản hồi độc lập 1.5B và 11 phản hồi sửa mới có 17 PASS, 30 FAIL. Loại bốn lịch PASS trùng, giữ 13 lịch khác nhau. [Accepted](../data/upgrade/accepted.jsonl), [rejected](../data/upgrade/rejected.jsonl) và [SFT](../data/upgrade/sft.jsonl) có nguồn và context đầy đủ. Đây là tập đối chiếu mới được giữ riêng; các export huấn luyện phát triển cũ không thay đổi. Không đếm 12 phản hồi đầu tái sử dụng thành 12 lần gọi mới.

## Gián đoạn và giới hạn ngân sách

Phiên 1.5B đầu tiên được monitor dừng sau 30 phản hồi đã lưu, khi working set đạt 1807,83 MB vượt ngưỡng 1800 MB; RAM hệ thống còn trên 5278 MB. Một request đang xử lý không có output lưu được. [Bằng chứng gián đoạn](../reports/upgrade/model15/interruption.json) và [các phiên RAM](../reports/upgrade/model15/resource_sessions.json) được giữ lại.

Giới hạn tiến trình được điều chỉnh lên 2200 MB, giữ nguyên ngưỡng dừng khi RAM hệ thống trống dưới 3072 MB. Sáu phản hồi còn lại được tiếp tục bằng cùng cấu hình và sample ID. Verifier, prompt, seed, số môn và các ràng buộc không thay đổi.

Có **83 record nâng cấp được lưu**, tương ứng **84 request bắt đầu đã biết** khi tính request dở dang. Vì vậy, so sánh khớp ba phản hồi được lưu/task nhưng không khớp tuyệt đối số request bắt đầu. Không tạo output, verdict hoặc token usage giả cho request dở dang. Thời gian request đã lưu không bao gồm toàn bộ thời gian tải model và request bị gián đoạn.

## Kiểm chứng và tái lập

`src.repair` audit parent, thứ tự thời gian, prompt, schema, sampling seed, raw verdict và mọi file xuất. Nó từ chối gọi tiếp sau PASS hoặc bỏ thiếu lượt sửa khi episode còn FAIL. Kiểm riêng luôn phân biệt request lỗi với phản hồi model sai.

Oracle độc lập mở rộng đạt 2.499 ca: 211 input LLM không trùng, 22 ca tấn công, một control và 2265 biến thể tạo có hệ thống. Có 318 oracle PASS, 2181 oracle FAIL; không có false acceptance/rejection quan sát được. Test còn kiểm giả mạo feedback, thay parent/seed, tự khai PASS, gọi dư sau PASS và phân biệt tỉ lệ phản hồi với tỉ lệ task thành công.

```powershell
python -m src.upgrade_eval --check
python scripts/run_upgrade.py
python scripts/verify_all.py
```

Dữ liệu đã hoàn tất được kiểm offline mà không khởi động model. Khi tiếp tục một thí nghiệm còn dở, orchestrator tải model chính thức nếu cần và chạy lần lượt từng server. File model 1.5B có 1.117.320.736 byte, revision và SHA-256 trong [manifest](../reports/models/qwen15.json), license Apache-2.0.

Working set cao nhất qua các phiên là khoảng 1808 MB; phiên feedback đạt 1803,82 MB và RAM trống thấp nhất 5183,55 MB. Monitor lấy mẫu khoảng một giây, không phải hạn mức RAM cứng. Các server đều đã dừng sau thí nghiệm. Không dùng các kết quả nhỏ này để tuyên bố model không mask, model khác hoặc miền task khác có cùng hiệu quả.
