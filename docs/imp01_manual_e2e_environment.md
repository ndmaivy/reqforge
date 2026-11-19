# IMP-01 — Manual E2E environment

Prepared 2026-11-16. This is a separate Manual environment, not the automated API database.

## Running endpoints

- Frontend: http://127.0.0.1:5175/
- Register: http://127.0.0.1:5175/register
- Login: http://127.0.0.1:5175/login
- Backend: http://127.0.0.1:18001
- Backend readiness: http://127.0.0.1:18001/ready
- Manual-only identity diagnostic: http://127.0.0.1:18001/__manual-e2e/identity

Use **127.0.0.1**, including in the browser: backend CORS allows this frontend origin.
The diagnostic is provided by the temporary Manual launcher, not an application API change.

## Database identity

- Container: `reqforge-imp01-manual-pgtest`
- Container ID: `d55587066b0ba7977d6f459a9007b16bd0bc87cbb1233421aa9b2c81b73ae612`
- PostgreSQL: 16.15 (`postgres:16-alpine`)
- Host/binding: `127.0.0.1:55435 → 5432`
- Database: `reqforge_imp01_manual_test`
- Role: `imp01_manual_test`
- Cluster ID: `7708713230530990114`
- Revision: `20261116_0014` (head)
- Schema: 21 tables including `alembic_version`; import/version/review/matching triggers enabled.
- New, dedicated volume: `reqforge_imp01_manual_pgdata` mounted at `/var/lib/postgresql/data`.
  No production or existing Manual/API volume is mounted. Do not remove this volume;
  it preserves the user's Manual inputs across container restarts.

Before creation: verified unique container/volume names and available ports. The new
cluster initially had only postgres/template0/template1. Created the previously absent
Manual database, verified it empty, then migrated it once to 0014. There is no code path
in the launcher to migrate a preexisting database. No seed, cleanup or data reset ran.
The database name is not in the automated cleanup allowlist. TEST_DATABASE_URL and
REQFORGE_ALLOW_TEST_DB_CLEANUP are explicitly absent in the backend process.

Random TEST-only DB credentials are retained in the new container configuration and
read privately in memory by the guarded launcher; no password is stored in source,
URL, report, command arguments or shell history. No production credentials were used.
AI is the application's `StubAIClient`; no controlled semantic AI or real provider is used.

## Checks actually performed

- Live identity through the **running FastAPI app's SQLAlchemy engine**: correct DB,
  role, cluster, port, revision and schema.
- `/ready` returns 200.
- Frontend HTML/deep links `/login` and `/register` return 200.
- Vite's actual transformed API module contains `VITE_API_BASE_URL=http://127.0.0.1:18001`.
- CORS preflight from http://127.0.0.1:5175 to the backend registration route succeeds.
- Protected `/api/v1/projects` returns 401 without login.
- Counts at handover: users=0, projects=0, feedback=0, batches=0, analysis_runs=0.

These are read-only smoke checks, not completion of the user's Browser E2E. No account,
project, feedback, import or undo has been created/executed by the assistant.

## Manual steps (VI)

1. Mở http://127.0.0.1:5175/register. Tự nhập tên, email TEST và mật khẩu riêng.
   Chưa có tài khoản được seed. Khi cần đăng nhập lại dùng `/login` với cùng thông tin.
2. Tự tạo Project, ví dụ `IMP-01 Manual`. Người tạo có quyền Owner.
3. Mở trang Phản hồi, Import `import_A.csv`: 3 phản hồi.
4. Import `import_B.csv`: 2 phản hồi. Tổng dự kiến 5.
5. Mở **Lịch sử nhập phản hồi**, kiểm tra đúng hai file và số lượng.
6. Chọn **Hoàn tác nhập** cho B. Dialog phải ghi `import_B.csv` và 2 phản hồi.
   Thử Hủy trước: vẫn còn 5. Mở lại và xác nhận: chỉ còn 3 phản hồi A.
7. B phải hiển thị Đã hoàn tác, giữ audit metadata và không còn action undo.
   Refresh trình duyệt: A và trạng thái B giữ nguyên.
8. Tuỳ chọn: tạo batch mới, Analyze một Feedback bằng stub rồi chờ run hoàn tất.
   Undo batch đó phải bị từ chối để bảo toàn Analysis history, kể cả khi stub tạo
   matching proposal thay vì User Need. Không giả định stub có chất lượng semantic AI thật.
9. Tuỳ chọn: tự tạo tài khoản Viewer/Editor và mời vào Project qua UI để kiểm tra quyền.
   Viewer chỉ đọc; hai Editor cùng undo một batch mới thì tối đa một người thành công.

Không Analyze A/B trước bước 6 nếu đang kiểm thử đường happy path NEW-only undo.

## Two CSV files (already created, NOT uploaded)

Folder: `/private/tmp/reqforge-imp01-manual-files/`.
File picker macOS: Cmd+Shift+G, paste this folder, then select the appropriate file.
Encoding UTF-8 BOM; header `content,source`; source values are SURVEY.

`import_A.csv`:

```csv
content,source
Tôi muốn xem lịch sử thanh toán.,SURVEY
Tôi cần tìm kiếm hóa đơn theo mã.,SURVEY
Tôi muốn tải hóa đơn đã thanh toán.,SURVEY
```

`import_B.csv`:

```csv
content,source
Tôi muốn đăng nhập bằng tài khoản Google.,SURVEY
Tôi muốn nhận thông báo qua email.,SURVEY
```

The user can also save the contents above into separate UTF-8 CSV files.

## Restart commands (only if these TEST processes have stopped)

The backend guarded launcher and nonsecret identity state are temporary local tooling:
`/tmp/reqforge_imp01_manual.py`, `/tmp/reqforge-imp01-manual-state.json`.
They do not modify application code or `.env`. Do not rerun `provision-new`.

```sh
# Terminal backend; use only this guarded Manual launcher
python3 /tmp/reqforge_imp01_manual.py verify
python3 /tmp/reqforge_imp01_manual.py serve
```

```sh
# Terminal frontend, from repository frontend/
VITE_API_BASE_URL=http://127.0.0.1:18001 npm run dev -- --host 127.0.0.1 --port 5175 --strictPort
```

Backend JWT signing key is temporary and newly generated on each launcher start;
restarting it requires login again, while users/projects/feedback stay in the new volume.
Do not start duplicate servers or kill unrelated processes to free a port. The launcher
fails if 18001 is occupied; Vite uses strictPort and will not silently move to another port.

Production 5432, old Manual 55432/55433, API verification 55434 and old application
ports 18000/5174 have not been changed. No automated test harness is run on this Manual
DB. No provider calls, commit, push or deploy were performed.
