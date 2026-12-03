# TranXuanTruong · Nhóm một người

- Tên nhóm: `TranXuanTruong`
- Lớp: `L3A`
- Nơi nộp: [repository GitHub của nhóm](https://github.com/XuanTruong28/K5-L3A-Track3-DAY19-TranXuanTruong-SyntheticDatasetLab), nhánh `main`.
- Bộ bài nộp trong repo: code (`src/`, `scripts/`, `tests/`, các file cấu hình), dataset (`data/`), README, TEAM và báo cáo/bằng chứng (`docs/`, `reports/`).
- Gói ZIP có thể tạo lại bằng `python scripts/package_submission.py` tại `dist/TranXuanTruong-L3A-Lab19.zip`; thư mục `dist/` không được lưu trong Git.
- Task: sinh lịch học có ràng buộc bằng model local, chấm bằng code, lọc thành dataset.

| STT | Họ và tên | MSSV | Phạm vi |
| --: | --- | --- | --- |
| 1 | Trần Xuân Truờng | 2A202603617 | Toàn bộ environment, verifier, dataset và báo cáo |

## TranXuanTruong-2A202603617

Nhóm có một thành viên, Trần Xuân Truờng, phụ trách toàn bộ công việc của bài lab. Codex được sử dụng như công cụ hỗ trợ.

### Phần việc phụ trách

Phạm vi phụ trách: xác định task và điều kiện đúng; xây dựng environment, verifier và các ca thử lừa; sinh, chấm, lọc dataset; thống kê và đánh giá kết quả; hoàn thiện README, tài liệu, kiểm tra và bộ bài nộp. File chính: `src/environment.py`, `src/verifier.py`, `src/generate.py`, `src/filter.py`, `src/report.py`; kiểm thử trong `tests/test_lab.py` và `tests/test_evaluation.py`.

### Kết quả kỹ thuật đã có

- Environment có task theo seed, các hành động gán môn vào phòng/ca và trajectory state trước/sau.
- Verifier kiểm JSON, đủ môn, ID, sức chứa, ca rảnh, trùng phòng và trùng giảng viên. Không tin state hoặc PASS do model tự khai.
- Bộ red team có 22 ca cố ý sai, gồm `success=true`, JSON key trùng, thiếu/trùng môn, lịch đúng trên snapshot khác. Kết quả thực tế nằm trong `reports/redteam.json`.
- Các lần thử không thành công được giữ riêng. Số liệu Main trong `reports/summary.json`; dữ liệu Main đã giữ trong `data/accepted.jsonl`, mẫu loại và lý do trong `data/rejected.jsonl`. Kết quả các giai đoạn bổ sung nằm trong `reports/upgrade/`, `reports/gpu_study/` và `reports/planner/`.
- Giai đoạn 0.5B ban đầu: đợt phát triển sinh 36 lượt trên 12 task, 10 PASS/26 FAIL; loại 2 lịch PASS trùng, giữ 8 mẫu. Đánh giá thêm 12 task mới, khóa cấu hình trước khi chạy: 36 lượt, 8 PASS/28 FAIL, giữ riêng 8 mẫu đánh giá. Giai đoạn này gồm 161 record đã lưu, trong đó 3 lỗi request được đếm riêng, không tính thành FAIL của model.
- Các đợt Main và Held-out dùng JSON schema và action mask cục bộ; pass rate phản ánh quá trình sinh có hỗ trợ ràng buộc từ code.
- Bộ chấm đặc tả độc lập đối chiếu 2.427 ca, chưa thấy nhầm PASS/FAIL trong tập đã kiểm. Có baseline ngẫu nhiên 2.400 lượt và đếm chính xác số lịch hợp lệ; baseline không được tính vào số mẫu LLM.
- Xuất 5 cặp preference PASS/FAIL cùng task từ tập phát triển, không dùng task đánh giá để tạo dữ liệu huấn luyện. Chưa thực hiện fine-tune.
- Nâng model local lên Qwen2.5-1.5B Q4_K_M, đối chiếu với 0.5B trên cùng 12 task seed 200–211. Tỉ lệ phản hồi PASS tăng từ 7/36 (19,44%) lên 16/36 (44,44%); số task giải được trong ba phản hồi tăng từ 5/12 lên 8/12.
- Triển khai vòng phản hồi từ verifier, tối đa hai lượt sửa. Sáu phản hồi đầu sai được sửa thành công một task; kết quả cuối 7/12 task, chưa vượt lấy mẫu độc lập 1.5B. Giữ đầy đủ các lượt FAIL và liên kết parent/feedback.
- Dataset 1.5B sau gộp và lọc trùng gồm 13 lịch hợp lệ trong `data/upgrade/accepted.jsonl`. Tại thời điểm kết thúc riêng giai đoạn nâng model/feedback, lịch sử có 244 record đã lưu và một request gián đoạn được ghi riêng; oracle đối chiếu 2.499 ca không có sai khác quan sát được và 42 tests PASS. Số liệu kiểm cuối sau các giai đoạn bổ sung được ghi bên dưới.
- Giai đoạn bổ sung: CPU 3B dừng sau hai phản hồi vì RAM thấp; đối chiếu GPU trên seed 300–311 đạt 12/36 PASS với 1.5B và 14/36 với 3B, cùng giải được 5/12 task. Trên seed 400–411, quy trình bản nháp/sửa và sampling độc lập đều giải được 4/12 task; bản nháp không đem lại cải thiện quan sát được.
- Toàn bộ lịch sử sau giai đoạn bổ sung có 388 record: 373 phản hồi lịch ứng viên, 12 bản nháp và 3 lỗi request; hai request gián đoạn được ghi riêng. Kiểm cuối gồm 50 tests PASS và 2.576 ca oracle không có sai khác quan sát được. Các tập đánh giá bổ sung không được gộp vào export huấn luyện phát triển.

**Sử dụng AI coding assistant:** Codex hỗ trợ đọc tài liệu, phân tích yêu cầu, lập kế hoạch, triển khai và chỉnh sửa code, chạy model, kiểm thử và hoàn thiện tài liệu. Thành viên phụ trách toàn bộ các hạng mục và chịu trách nhiệm về nội dung bài nộp.

### Giải thích verifier và một mẫu bị loại

Verifier không tin nhãn thành công hoặc state cuối do model khai. Nó đọc JSON, tạo state rỗng, chạy lại từng action và kiểm độc lập lịch cuối. Mỗi môn phải xuất hiện đúng một lần, đủ sức chứa và đúng ca; các môn không được trùng phòng hoặc giảng viên cùng ca. Mẫu `schedule-0000-easy-a2` bị loại với lý do `room_conflict`: các action tạo lịch trùng phòng cùng ca. Output và trajectory được lưu trong `data/rejected.jsonl`.

### Bằng chứng chạy lại

```powershell
python scripts/verify_all.py
python -m src.demo
```

Hai lệnh trên không khởi động model. `reports/verification.json` và `reports/tests.txt` lưu bằng chứng kiểm tra; `docs/IMPLEMENTATION.md` trình bày thiết kế và cơ chế hoạt động.

### Giới hạn

- Chưa train/fine-tune, chưa đánh giá dữ liệu ngoài miền và chưa đánh giá lịch học thực tế quy mô lớn.
- Kết quả chỉ áp dụng cho miền task và phương pháp sinh có ràng buộc đã mô tả; chưa chứng minh model vượt baseline ngẫu nhiên.
- Trên tập đối chiếu mới, 1.5B có tỉ lệ PASS quan sát cao hơn baseline nhưng chưa có kết luận tổng quát; hard vẫn 0/12 PASS. Một request bị dừng bởi ngưỡng RAM rồi thử lại, nên ngân sách request bắt đầu không khớp tuyệt đối dù có ba phản hồi được lưu cho mỗi task/phương pháp độc lập.
