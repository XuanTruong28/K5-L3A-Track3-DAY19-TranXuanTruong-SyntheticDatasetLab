# Đánh giá bổ sung và đối chiếu chất lượng

Báo cáo trình bày kết quả đánh giá generator, kiểm tra verifier độc lập, đối chiếu baseline và phân tích độ đa dạng. Mọi số liệu được tính từ các file dữ liệu và cấu hình đã lưu.

Phần dưới ghi nhận giai đoạn 0.5B ban đầu. Giai đoạn nâng lên 1.5B và phản hồi sửa lỗi được trình bày riêng trong [MODEL_UPGRADE.md](MODEL_UPGRADE.md), với tập task mới và kết quả được tính lại độc lập.

## Task mới và chống rò dữ liệu

[evaluation_plan.json](../reports/evaluation_plan.json) khóa trước thời điểm tất cả request đánh giá: cùng model, prompt và cấu hình Main; seed task 100–111, ba lượt mỗi task, không chọn lại seed sau khi xem kết quả. Có hash config, prompt, model và bản ghi revision. Runner kiểm hash model thực tế, lưu hash executable và giám sát RAM.

Tập phát triển dùng seed 0–11; tập đánh giá dùng 100–111. [splits.json](../data/splits.json) ghi rõ không trùng ID hoặc hash task. Tám mẫu đánh giá không gộp vào SFT hoặc preference của tập phát triển. Đây là đánh giá **generator cố định trên task mới trong cùng miền**, không phải đánh giá model sau fine-tune hoặc ngoài phân phối.

| Chỉ số | Phát triển | Task mới giữ riêng |
|---|---:|---:|
| Task / lượt | 12 / 36 | 12 / 36 |
| PASS / FAIL | 10 / 26 | 8 / 28 |
| Pass rate | 27,78% | 22,22% |
| Lịch khác nhau giữ được | 8 | 8 |
| Task có mẫu giữ | 5/12 | 6/12 |
| Task có cả PASS và FAIL | 3/12 | 6/12 |
| Hard: PASS / lượt | 0/12 | 1/12 |

Nguồn: [summary phát triển](../reports/summary.json), [summary đánh giá](../reports/heldout/summary.json). Khác biệt giữa hai tập nhỏ không đủ kết luận về độ ổn định thống kê. Có cả thành công và thất bại, không loại bỏ task khó khỏi báo cáo.

## Bộ kiểm tra độc lập

`src/oracle.py` là một implementation đặc tả riêng: parse riêng, kiểm ràng buộc trực tiếp và kiểm từng cặp môn. Nó không import environment/verifier production. Đối chiếu các input không trùng:

| Nguồn | Số ca |
|---|---:|
| Output model thật sau loại input trùng cho audit | 139 |
| Ca cố tình lách | 22 |
| Control đúng | 1 |
| Biến thể trên 100 task seed 1000–1099 | 2265 |
| **Tổng** | **2427** |

Oracle chấp nhận 298, loại 2129; production khớp trong toàn bộ tập này: **0 false acceptance, 0 false rejection quan sát được**. Đây là kiểm tra tự động hữu hạn, không phải chấm tay hay chứng minh chính xác tuyệt đối. `tests/test_evaluation.py` còn thay giả grader thành luôn PASS và xác nhận audit bắt được 22 false acceptance, để kiểm bộ audit có khả năng báo lỗi.

## So sánh action mask có đối chiếu

So sánh 36 cặp Unmasked/Main: cùng task, prompt, seed lấy mẫu, model, temperature, top_p và max_tokens. Hàm phân tích từ chối so sánh nếu các cấu hình khác ngoài mask hoặc thiếu cặp. Có **10 FAIL→PASS**, **26 FAIL→FAIL**, không có cặp PASS→FAIL.

Kết quả phản ánh việc code bỏ các lựa chọn sai cục bộ khỏi schema. Nó không chứng minh model tự giải tốt hơn khi không có mask. Runtime không bảo đảm tái sinh cùng từng byte dù dùng seed; replay output đã lưu mới là bằng chứng tính lại được.

## Baseline ngẫu nhiên

Baseline Python chọn độc lập, đều trong các phòng/ca hợp lệ cục bộ, không tránh xung đột toàn cục và không gọi solver để chọn đáp án. Nó dùng cùng miền hành động với model có mask. Mỗi task có 100 lượt, seed cố định; mọi output lưu trong [random_baseline.jsonl](../data/random_baseline.jsonl), gắn nhãn rõ không phải LLM.

| Baseline | Phát triển | Task mới |
|---|---:|---:|
| 100 lượt/task: PASS / tổng | 301/1200 | 257/1200 |
| Tỉ lệ mẫu ngẫu nhiên | 25,08% | 21,42% |
| Xác suất chính xác từ đếm hết lịch | 25,59% | 21,66% |
| Cùng ngân sách 3 lượt/task: PASS / 36 | 13/36 | 7/36 |
| Model có mask: PASS / 36 | 10/36 | 8/36 |

**Chưa có bằng chứng model vượt chọn ngẫu nhiên trong miền đã được code giới hạn.** Trên tập phát triển, baseline cùng ngân sách tốt hơn ở seed baseline này. Các kết quả chỉ áp dụng cho mẫu và cấu hình đã chạy; 2.400 mẫu baseline không được tính vào số mẫu LLM.

## Độ đa dạng và khả năng sử dụng dataset

Code đếm tất cả lịch hợp lệ bằng duyệt có cắt nhánh: tập phát triển có tổng 182 lịch hợp lệ phân biệt theo task; tập đánh giá có 241. Model tìm được lần lượt 8 và 8 lịch khác nhau, chỉ phủ một phần nhỏ không gian nghiệm. [evaluation.json](../reports/evaluation.json) có số tổ hợp cục bộ, số lịch hợp lệ và độ phủ theo từng task. Đây là độ đa dạng tổ hợp của lịch, không phải thước đo đa dạng ngôn ngữ.

Xuất [5 cặp preference](../data/preferences.jsonl) trên ba task phát triển có cả PASS/FAIL: chosen là PASS, rejected là FAIL thật trên cùng task và prompt. Một lịch PASS trùng không được dùng làm negative. Oracle kiểm lại nhãn. Cặp được xuất để có thể thử preference training về sau; **chưa chạy training hoặc đo lợi ích sau training**.

## Tái lập và tài nguyên

```powershell
python -m src.evaluate --check
python scripts/verify_all.py
```

Không cần model, Internet hoặc thư viện ngoài. Script tính lại plan, thời điểm khóa, split, so sánh, baseline, oracle, độ đa dạng và nhãn preference rồi đối chiếu file đã lưu. Nó từ chối nếu có thay đổi config, dữ liệu hoặc export không được cập nhật đúng.

Model ở lượt task mới dùng working set cao nhất quan sát được **578,43 MB**, RAM trống thấp nhất **6505,82 MB**; [báo cáo](../reports/heldout/resource_usage.json). Model đã tắt. Không suy số này thành tổng RAM VS Code hoặc hạn mức RAM cứng.

## Đối chiếu rubric

| Tiêu chí | Bằng chứng |
|---|---|
| Verifier kiểm đúng/sai | Replay, kiểm ràng buộc cuối và đối chiếu với oracle độc lập |
| Tự thử lừa | 22 ca tấn công, control hợp lệ và test phát hiện grader luôn PASS |
| Số liệu trung thực | Raw, manifest, script tính lại, baseline và các lần chạy thất bại được lưu riêng |
| Ý tưởng và giới hạn | Task xếp lịch có ràng buộc; mô tả rõ masking, miền task và phần chưa training |
