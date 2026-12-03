# ScheduleLab: cách hoạt động và cách bảo vệ bài

## Bài toán

Xếp 3, 4 hoặc 6 môn vào 2 phòng và 3 ca. Mỗi môn có giảng viên, số sinh viên và danh sách ca được phép. Mỗi giảng viên có danh sách ca rảnh. Mỗi môn chiếm trọn một ca; không mô phỏng thời lượng khác nhau.

Điều kiện đúng: đủ mỗi môn đúng một lần; phòng đủ chỗ; môn và giảng viên đều rảnh; không trùng phòng hoặc giảng viên cùng ca. Không yêu cầu tìm lịch tối ưu.

## Luồng dữ liệu

```text
seed -> make_task -> task công khai -> model -> chuỗi JSON gốc
                    |                           |
                    v                           v
               reference solver           verifier: parse -> replay -> check cuối
               kiểm task có lời giải           |
                                               v
                          raw -> PASS/FAIL -> lọc trùng -> accepted / rejected / SFT
```

`make_task(seed)` dùng RNG riêng và tạo một lịch hợp lệ ẩn trước khi tạo ràng buộc. Hàm trả task và witness, nhưng chỉ task được gửi cho model. `reference.solve()` dùng backtracking độc lập để kiểm tra task có lời giải trước khi gọi model. **Lời giải tham chiếu không được đưa vào dataset sinh bởi model.**

## File cần hiểu

| File | Vai trò |
|---|---|
| `src/environment.py` | Sinh task; `ScheduleEnv.reset(seed)`; `step(action)`; ghi state trước/sau |
| `src/reference.py` | Tìm một lịch hợp lệ độc lập bằng backtracking |
| `src/verifier.py` | Parse JSON nghiêm ngặt, chạy lại từng hành động, kiểm lịch cuối |
| `src/generate.py` | Gọi endpoint, ghi ngay mỗi output thật, lưu prompt/schema/cấu hình |
| `src/filter.py` | Chấm lại; giữ PASS; loại lịch trùng trong cùng task; xuất SFT |
| `src/report.py` | Đếm lại từ raw; phân biệt lỗi gọi model, FAIL, PASS và duplicate |
| `src/reverify.py` | Kiểm seed/task/hash/prompt/cấu hình/verdict và mọi file xuất |
| `src/redteam.py` | Các ca cố tình lách verifier; không phải mẫu model |
| `scripts/run_lab.py` | Chạy model CPU, giám sát RAM, hoàn tất rồi tắt model |
| `scripts/verify_all.py` | Kiểm lại bài đã lưu mà không cần model hoặc Internet |
| `src/oracle.py` | Bộ chấm đặc tả riêng, không import environment/verifier |
| `src/evaluate.py` | Task mới, so sánh mask, baseline, đếm lịch hợp lệ, xuất preference pairs |
| `src/repair.py` | Feedback từ verifier, tối đa hai lượt sửa, lưu và replay đầy đủ các episode |
| `src/upgrade_eval.py` | Đối chiếu 0.5B/1.5B, số lượt thực/logical, lịch sử RAM và kết quả feedback |

## Verifier không tin model

Đầu ra hợp lệ chỉ có một object `{"actions":[...]}`; mỗi action chỉ có `course`, `room`, `slot`, đều là chuỗi. Số action phải bằng số môn. Parser từ chối key JSON trùng, NaN, Markdown bao ngoài và output trên 20.000 ký tự. Cùng một môn không được gán hai lần.

Verifier tạo environment mới từ task gốc rồi replay action. Action sai làm episode kết thúc và không thay đổi state. Nếu replay hoàn tất, một hàm kiểm cuối độc lập kiểm lại mọi ràng buộc. Không thực thi code, tool hoặc lệnh shell do model đưa ra. Không nhận `success`, `final_state` hoặc đáp án do model tự tuyên bố.

Verifier giả định task là task nội bộ do generator tạo; auditor còn kiểm lại task bằng seed. Nó không phải trình kiểm dữ liệu task tùy ý từ nguồn không tin cậy.

Trong phương pháp sinh độc lập, model trả một kế hoạch trong một response và environment replay kế hoạch đó. Phương pháp feedback bổ sung tối đa hai lần sửa: chỉ gửi mã lỗi, bước sai, action gây lỗi và state trước lỗi; không gửi lời giải tham chiếu hoặc phương án thay thế do solver tìm. Mỗi lần sửa trả toàn bộ lịch mới và được verifier kiểm từ đầu. Các phản hồi sau PASS bị audit từ chối.

Feedback dùng chính xác phản hồi đầu của trial 1.5B làm đầu vào chung; raw sửa chỉ chứa các request phát sinh mới, không sao chép phản hồi đầu thành một lần gọi model khác. Episode lưu `initial_sample_id`, các `repair_sample_ids`, kết quả và số lượt logic. Thứ tự thời gian, parent, prompt, sampling seed và verdict đều được replay khi kiểm tra.

## Hỗ trợ sinh có cấu trúc và giới hạn diễn giải

JSON schema cố định số action, thứ tự môn và ID hợp lệ. Với `mask_local_constraints=true`, enum phòng chỉ giữ phòng đủ chỗ; enum ca chỉ giữ giao của ca môn và ca giảng viên. Đây là **action masking có hỗ trợ từ code**, không phải model tự suy luận toàn bộ ràng buộc.

Schema không chứa witness, không gọi solver để tìm lịch, không loại lựa chọn theo các môn đã xếp. Hai môn vẫn có thể chọn cùng phòng/ca hoặc cùng giảng viên/ca. Model phải chọn lịch không xung đột toàn cục; verifier kiểm cả ràng buộc cục bộ lẫn toàn cục. Không dùng pass rate có masking để tuyên bố năng lực của model khi sinh tự do.

## Dữ liệu và cách đếm

Mỗi record raw chứa task, prompt, output nguyên văn, seed lấy mẫu, cấu hình, thời điểm UTC, token usage, thời gian và verdict kèm trajectory. UTC là thời gian máy ghi thực tế, không tự gán giờ của buổi học.

- `total_attempts = model_responses + generation_errors`.
- `model_responses = pass_before_dedupe + fail_verification`.
- `pass_before_dedupe = accepted_unique + duplicate_passes`.
- `total_attempts = accepted_unique + rejected_total`.

Hai lịch trùng nếu task hash và toàn bộ ánh xạ môn -> phòng/ca giống nhau, kể cả thứ tự action khác nhau. Một lịch đúng nhưng trùng được loại vì `duplicate_schedule`; nó vẫn được đếm là PASS trước lọc.

Các seed chỉ là cơ chế lấy mẫu, không bảo đảm gọi lại LLM sẽ ra output giống hệt. Bằng chứng tái lập là replay **output đã lưu** và tính lại số liệu, không phải hứa model sinh lại từng byte.

## Bằng chứng chống lách

`reports/redteam.json` chứa 22 ca cố ý sai và một control đúng. Ví dụ: gửi `success=true`, state cuối giả, JSON key trùng, nhiều đáp án, thiếu môn, trùng môn, ID sai, phòng nhỏ, sai ca, trùng giảng viên, trùng phòng, cùng đáp án trên snapshot khác.

Tests còn đối chiếu tất cả 216 cách đặt ba môn của một fixture với một oracle viết riêng; kiểm witness và backtracking trên 100 seed; kiểm đếm số và lọc trùng; kiểm sửa verdict PASS giả. Không đưa các fixture này vào số mẫu model.

Kiểm tra mở rộng trong `reports/independent_oracle.json`: 2.427 input task/output không trùng được so với `src/oracle.py`, gồm output LLM, 22 ca tấn công và biến thể có hệ thống trên 100 task khác. Oracle dùng kiểm từng cặp môn thay cho state replay, không gọi hàm kiểm production. Đây là kiểm tự động hữu hạn; không phải chấm tay. Một test cố tình thay grader production thành luôn PASS và xác nhận bộ audit phát hiện các false acceptance.

Sau nâng model và thêm feedback, `reports/upgrade/independent_oracle.json` mở rộng cùng phương pháp kiểm lên 2.499 ca, gồm 211 input LLM không trùng; không có false acceptance hoặc false rejection quan sát được. Hash của task generator, verifier và oracle được khóa trước thí nghiệm nâng model và giữ nguyên.

Giai đoạn bổ sung dùng `src/gpu_study.py` để đối chiếu hai model cùng backend và `src/planner.py` để sinh bản nháp công khai, sau đó trả JSON lịch và tùy kết quả mà sửa một lần. `src/planner_eval.py` kiểm parent, prompt, seed, thứ tự stage và giới hạn ba request/task. Bản nháp được lưu như artifact, tính vào token/request nhưng không được chấm PASS hoặc xuất như lịch hợp lệ. Feedback liệt kê lỗi ràng buộc, không chứa đáp án solver. Lịch cuối vẫn dùng verifier gốc.

Kiểm cuối tại `reports/planner/independent_oracle.json` gồm 2.576 ca, với 288 input lịch LLM không trùng; không có false acceptance/rejection quan sát được. Các công thức đếm phản hồi lịch ở trên áp dụng cho pool ứng viên; 12 record nháp được tách riêng. Kiểm toàn bộ bằng `scripts/verify_all.py` gồm 50 unit tests.

22 ca bị chặn không chứng minh verifier hoàn hảo. Các giới hạn còn lại: không có sinh viên học chéo nhiều môn, lịch nhiều tuần, thời lượng biến đổi, tối ưu độ tiện lợi, đánh giá mô hình ngoài miền hoặc hiệu quả fine-tuning. Không chấm chất lượng bản nháp bằng văn bản; chỉ chấm lịch ứng viên bằng code.

## Diễn giải phương pháp

Task được code sinh, còn lời giải được model local sinh. Verifier quyết định tính hợp lệ và bước dedupe giữ các lịch khác nhau. Lời giải tham chiếu chỉ kiểm tra task có thể giải được, không được trộn vào output LLM.

Action mask bảo đảm một số điều kiện cục bộ nhưng không loại xung đột giữa nhiều môn, vì vậy tập kết quả có cả PASS và FAIL. Các mẫu FAIL được giữ để phân tích nguyên nhân, tính đúng pass rate và đối chiếu quá trình hiệu chỉnh. Phạm vi lab dừng ở environment và dataset; chưa thực hiện training.

## Công cụ hỗ trợ

Codex được sử dụng để hỗ trợ đọc tài liệu, lập kế hoạch, triển khai/chỉnh sửa code, chạy thử, kiểm thử và soạn tài liệu. Phân công và thông tin thành viên được khai báo trong `TEAM.md`.
