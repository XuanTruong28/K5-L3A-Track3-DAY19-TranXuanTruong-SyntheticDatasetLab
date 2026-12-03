# Chạy và kiểm tra bài lab

## Điều kiện

- Python 3.11+; đã chạy thực tế trên Python 3.14.6 Windows x64.
- Code dùng thư viện chuẩn; không cần `pip install`, Docker, SQLite server hoặc API trả phí.
- Kiểm lại dataset đã nộp: không cần model, GPU hoặc Internet.
- Sinh mới bằng script portable: Windows x64, tải model/runtime một lần. Bản 0.5B cần ít nhất 3 GB RAM trống lúc bắt đầu; thí nghiệm GPU 1.5B/3B yêu cầu 6 GB RAM trống và GPU NVIDIA/CUDA tương thích. Chừa khoảng 1 GB đĩa cho bản CPU 0.5B; bộ nhiều model/CUDA cần khoảng 8 GB trở lên kể cả file tải tạm.
- Thông tin nhóm và thành viên được lưu trong `team.json` và `TEAM.md`.

Chạy lệnh từ thư mục gốc repo, trong PowerShell:

```powershell
python scripts/verify_all.py
```

Script chạy 50 tests, 22 ca red team, replay các dataset và file xuất, kiểm thông tin thành viên và tính nhất quán báo cáo. Nó tính lại 2.576 ca đối chiếu độc lập của bộ dữ liệu mở rộng, baseline, split, preference, kết quả nâng model, episode feedback, đối chiếu GPU và workflow bản nháp. Không khởi động model. Kết quả lưu trong `reports/verification.json` và `reports/tests.txt`.

Xem một lịch thật đã giữ và các ví dụ bị loại bằng `python -m src.demo`.

Xem dataset 1.5B đã cải thiện bằng `python -m src.demo --data-dir data/upgrade`.

Lệnh `python scripts/package_submission.py` tạo gói nộp sau khi kiểm tra offline, thông tin thành viên, CRC và SHA-256 mọi file trong ZIP. Đầu ra là `dist/TranXuanTruong-L3A-Lab19.zip`.

Sau khi đóng gói, chạy `python scripts/check_submission.py` để kiểm hash ZIP so với workspace, biên dịch cú pháp Python, kiểm liên kết tài liệu và chạy lại toàn bộ gate cùng các lệnh demo/đối chiếu từ thư mục giải nén tạm. Lệnh không gọi model; bằng chứng lưu ở `dist/submission_check.json`, bên ngoài ZIP để tránh vòng lặp hash. Nếu workspace thay đổi sau đóng gói, cần tạo lại ZIP trước khi kiểm.

`.gitattributes` giữ nguyên byte khi commit/clone để SHA-256 trong plan và manifest không thay đổi do Git tự chuyển LF/CRLF. Không chuyển mã hóa hoặc dấu xuống dòng của raw và các source đã được ghim hash.

## Sinh dữ liệu mới hoặc tiếp tục lượt đang dở

```powershell
python scripts/bootstrap_model.py
python scripts/run_lab.py
```

Bootstrap tải bản CPU portable của llama.cpp và model GGUF chính thức, không cài vào Windows hoặc VS Code. URL, revision và SHA-256 nằm trong `reports/runtime_manifest.json`. Model và executable nằm trong `.runtime/`, bị Git bỏ qua.

Runner dùng 2 luồng, 1 request đồng thời, context 2048, batch 64 và không dùng GPU. Nó từ chối bắt đầu khi RAM trống dưới 3 GB; dừng sinh nếu RAM trống xuống dưới 2 GB hoặc working set model vượt 1200 MB. Đây là giám sát theo mẫu khoảng 1 giây, không phải hạn mức cứng của hệ điều hành. Số đo nằm trong `reports/resource_usage.json`.

Mỗi output được flush và fsync xuống đĩa ngay. Runner tắt model trong `finally`, kể cả có lỗi thông thường/Ctrl+C. Nếu process bị cưỡng bức đóng hoặc máy mất điện, kiểm Task Manager và tắt `llama-server.exe` thuộc repo nếu còn. Không có cơ chế khởi động model cùng Windows.

Nếu raw đã đủ các sample ID, chạy lại cùng cấu hình không sinh thêm và không nhân đôi dữ liệu. Nếu cấu hình khác, generator từ chối trộn vào raw cũ. Để mở thí nghiệm mới, dùng endpoint riêng đã chạy và đường dẫn output mới, ví dụ:

```powershell
python -m src.generate --config config.json --output data/new_run/raw.jsonl
python -m src.filter --input data/new_run/raw.jsonl --output-dir data/new_run
python -m src.report --input data/new_run/raw.jsonl --output reports/new_run_summary.json
python -m src.reverify --input data/new_run/raw.jsonl --data-dir data/new_run --summary reports/new_run_summary.json
```

Các lần chạy được lưu riêng cùng lý do thay đổi cấu hình. Record lỗi request được giữ như bằng chứng một attempt và không được tính thành FAIL của model.

Với raw và các file xuất đã hoàn tất, runner audit và thoát ngay, **không bật model và không ghi đè báo cáo RAM lịch sử**. Task đánh giá đã có thể kiểm lại bằng:

```powershell
python scripts/run_lab.py --config configs/heldout.json --data-dir data/heldout --report-dir reports/heldout
python -m src.evaluate --check
```

`reports/evaluation_plan.json` được khóa trước khi sinh task đánh giá; hash của plan được đối chiếu khi kiểm tra. Thí nghiệm khác sử dụng bộ file mới. Tám mẫu đánh giá và export trong `data/heldout` được giữ riêng, không gộp vào `data/sft.jsonl` hoặc `data/preferences.jsonl`.

## Nâng model local và feedback

```powershell
python scripts/run_upgrade.py
python -m src.upgrade_eval --check
```

Khi toàn bộ dữ liệu đã có, hai lệnh chỉ kiểm offline và không khởi động model. Trên bộ file thí nghiệm mới chưa có dữ liệu, orchestrator tải model 1.5B chính thức, đối chiếu SHA-256 và chạy lần lượt baseline 0.5B, baseline 1.5B và feedback; không chạy hai model cùng lúc. Runtime portable dùng chung. Cấu hình đã khóa trong `reports/upgrade/plan.json`; kết quả gốc vẫn được giữ nguyên.

1.5B dùng tối đa 2.200 MB working set theo monitor, chỉ khởi động khi có ít nhất 4.096 MB RAM trống và dừng nếu RAM trống dưới 3.072 MB. Các phiên chạy được giữ trong `resource_sessions.json`. Phiên đầu chạm ngưỡng cũ 1.800 MB sau 30 phản hồi đã lưu; một request dở dang được lưu bằng chứng riêng trong `interruption.json`, không được giả thành phản hồi model hoặc bỏ khỏi phân tích ngân sách.

Dataset nâng cấp và export trong `data/upgrade` thuộc tập đối chiếu seed 200–211, không gộp vào export huấn luyện phát triển. Không dùng cùng tập này làm test chưa từng quan sát sau khi tiếp tục chỉnh phương pháp.

## Thí nghiệm GPU và bản nháp

```powershell
python scripts/run_gpu_study.py
python scripts/run_planner.py
```

Với gói dữ liệu đã hoàn tất, hai lệnh kiểm offline và thoát, không cần model/CUDA. Chỉ trên bộ thí nghiệm chưa hoàn tất, runner mới dùng runtime và model local. GPU study chạy hai model lần lượt, không chạy đồng thời. Runtime CUDA portable ở `.runtime`, không cài driver hệ thống; thí nghiệm đã kiểm full offload trên RTX 3050 4 GB. Working set budget 3.584 MB, RAM trống khởi động ít nhất 6.144 MB, ngưỡng dừng 3.072 MB; lấy mẫu khoảng một giây, không phải giới hạn cứng.

CPU 3B đã dừng do RAM trống dưới ngưỡng; giữ nguyên hai phản hồi và request dở dang. `scripts/run_model3.py` từ chối tự thử lại phiên này nếu không có `--resume-cpu`. Không coi đây là phép đo độ chính xác hoàn tất. Kết quả đầy đủ trong [MODEL3_AND_PLANNING.md](MODEL3_AND_PLANNING.md).

## Tính lại từng phần, không cần model

```powershell
python -m unittest discover -s tests -v
python -m src.redteam
python -m src.filter
python -m src.report
python -m src.reverify --output reports/audit.json
```

Hai lệnh filter/report tái tạo file dẫn xuất từ raw. `reverify` chỉ đọc, đối chiếu và báo lỗi nếu metadata, verdict, export hoặc summary không khớp. Mặc định nó từ chối thí nghiệm thiếu lượt. Chỉ dùng `--allow-incomplete` cho các lần thử đã ghi rõ là dừng dở, không dùng để tuyên bố dataset chính hoàn tất.

## Lỗi thường gặp

| Hiện tượng | Xử lý |
|---|---|
| `Port already in use` | Đóng server cũ do chính repo chạy hoặc chọn port khác trong config; runner không chiếm tiến trình lạ |
| RAM thấp | Đóng ứng dụng nặng; ưu tiên kiểm offline; model được dừng khi chạm ngưỡng |
| `request_or_response_error` | Xem `.runtime/server.log`, `.runtime/generation.log`; kiểm `/health`; không sửa output lỗi thành output đúng |
| `different experiment` | Dùng output path mới cho cấu hình mới |
| `Experiment is incomplete` | Tiếp tục cùng manifest/cấu hình hoặc báo rõ dừng dở |
| `Saved verification mismatch` | Không tin nhãn cũ; tìm nguyên nhân thay đổi task/verifier/output và chấm lại pool |

## Nguồn và license

- [Qwen2.5-0.5B-Instruct-GGUF chính thức](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF): model card ghi Apache-2.0; [license](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/blob/main/LICENSE).
- [Qwen2.5-1.5B-Instruct-GGUF chính thức](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF): Apache-2.0; revision và SHA-256 trong `reports/models/qwen15.json`.
- [Qwen2.5-3B-Instruct-GGUF chính thức](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF): giấy phép `qwen-research`; revision và SHA-256 trong `reports/models/qwen25_3b.json`. Không áp dụng Apache-2.0 của bản 1.5B cho bản 3B.
- [llama.cpp b12939](https://github.com/ggml-org/llama.cpp/releases/tag/b12939): [MIT license](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE).
- [Đề lab gốc](LAB_INSTRUCTIONS.md), [rubric](../RUBRIC.md), [guide offline](../guide/index.html).

Dữ liệu đầu vào model hoàn toàn tổng hợp. Tài liệu đề bài và rubric gốc được giữ nguyên nội dung; giấy phép của model và runtime theo các nguồn dẫn trên.
