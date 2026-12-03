# Đối chiếu 3B local và quy trình bản nháp

## Thiết kế

Mục tiêu là kiểm tra tăng kích thước model hoặc thêm bước lập bản nháp có cải thiện lịch hợp lệ hay không. Giữ nguyên environment, verifier, oracle và action mask cục bộ; không gửi witness hoặc đáp án backtracking cho model. Mỗi thí nghiệm khóa plan trước request đầu. Task của từng giai đoạn được giữ riêng khỏi export huấn luyện phát triển.

CPU 3B trên seed 200–211 chỉ lưu hai phản hồi FAIL rồi dừng vì RAM trống dưới ngưỡng. Có một request chưa lưu được phản hồi, ghi trong [interruption](../reports/model3/interruption.json). Đây là trial chưa hoàn tất, không dùng 0/2 để ước lượng độ chính xác model.

Đối chiếu GPU dùng Qwen2.5-1.5B và 3B Q4_K_M trên cùng llama.cpp/CUDA, seed 300–311, cùng prompt/schema/sampling seed, temperature 0.8, top_p 0.95, tối đa 400 token/lịch và ba phản hồi/task. [Plan](../reports/gpu_study/plan.json) · [Kết quả](../reports/gpu_study/comparison.json).

## Kết quả cùng tập task

| Phương pháp | PASS lịch ứng viên | Task có ít nhất một PASS |
|---|---:|---:|
| GPU 1.5B, seed 300–311 | 12/36 — 33,33% | 5/12 — 41,67% |
| GPU 3B, seed 300–311 | 14/36 — 38,89% | 5/12 — 41,67% |
| GPU 3B độc lập, seed 400–411 | 12/36 — 33,33% | 4/12 — 33,33% |
| GPU 3B bản nháp/sửa, seed 400–411 | 4/22 lịch; không so trực tiếp tỉ lệ với sampling | 4/12 — 33,33% |

3B tăng hai phản hồi PASS trên tập GPU đầu, không tăng số task giải được. Không so trực tiếp 38,89% của tập này với 44,44% của tập seed 200–211 để kết luận model tốt hơn hoặc kém hơn: độ khó của task khác nhau và mẫu nhỏ.

Workflow trên seed 400–411 gọi model lập bảng nháp công khai, sau đó sinh JSON lịch và sửa tối đa một lần nếu FAIL; dừng khi PASS, tối đa ba request/task. [Plan](../reports/planner/plan.json) · [Kết quả](../reports/planner/comparison.json). Có 34 request thật: 12 bản nháp, 12 lịch đầu và 10 lịch sửa. Hai lịch đầu PASS và hai lượt sửa thành công; tổng bốn task được giải, bằng lấy mẫu độc lập. Không gán PASS cho bản nháp hoặc loại lượt nháp khỏi chi phí.

Baseline dùng 14.799 token được runtime báo cáo, workflow dùng 21.372; tổng thời gian request tương ứng 38,0631 và 75,25 giây. Workflow có giới hạn 600 token cho nháp và 400 cho lịch, vì vậy chỉ so cùng trần số request/task, không tuyên bố cùng ngân sách token. Kết quả không cho thấy lợi ích của quy trình nháp trên tập này.

## Tài nguyên và giới hạn

CPU 3B đạt working set 3.269,56 MB, RAM trống thấp nhất 2.845,16 MB trước khi monitor dừng. Các phiên GPU hoàn tất đều full offload, một model và một request tại một thời điểm, context 2048, batch 64, hai CPU threads. GPU study: working set đỉnh 1.593,2 MB (1.5B) và 2.523,71 MB (3B); RAM trống thấp nhất tương ứng 4.883,79 và 4.270,37 MB. Workflow 3B đạt đỉnh 2.964,36 MB, RAM trống thấp nhất 4.432,95 MB. Đây là working set process và RAM hệ thống, không phải số đo VRAM; monitor khoảng một giây không bảo đảm hạn mức cứng.

Mọi model được dừng sau phiên. Runtime CUDA portable và trọng số nằm ngoài gói nộp. Bản 3B dùng giấy phép `qwen-research`, xem [RUNBOOK](RUNBOOK.md#nguồn-và-license).

Các thí nghiệm bổ sung chưa chứng minh cách tăng mạnh hơn mốc 44,44% của đợt 1.5B trước; hard vẫn không có PASS trong những đợt này. Không sửa verifier, giảm độ khó sau khi xem output hoặc bỏ FAIL khỏi thống kê. Hướng nghiên cứu tiếp theo có thể là tác nhân chọn từng action theo state hiện tại; đó là một phương pháp hỗ trợ khác cần tập task mới và hạch toán chi phí riêng, chưa được triển khai hoặc tuyên bố có kết quả.

## Kiểm chứng offline

```powershell
python scripts/verify_all.py
python scripts/run_gpu_study.py
python scripts/run_planner.py
```

Với các artifact đã lưu, không lệnh nào ở trên khởi động model. Bộ kiểm cuối gồm 50 unit tests, replay các trial hoàn tất và đánh dấu đúng trial dừng dở. Oracle riêng đối chiếu 2.576 input lịch không trùng, không có sai khác quan sát được; đây là tập kiểm hữu hạn.
