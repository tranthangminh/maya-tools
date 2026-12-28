# Maya Tools

Bộ tool Maya: MAX Collections, UV Max Power và vài script sưu tầm. Chạy trên Maya 2018, 2019 và 2027.

> Trong này có script của tác giả khác (Ari, Joe Wu, Kuan Yu, John Germann, Carlos Rico Adega). Danh sách và điều kiện: [THIRD-PARTY.md](MayaTools/_Docs/THIRD-PARTY.md).

**[Tải bản mới nhất](https://github.com/tranthangminh/maya-tools/releases/latest)** · [Bản dev](https://github.com/tranthangminh/maya-tools/releases/download/dev/Maya.Tools.zip) (vừa push, chưa kiểm tra) · [Các phiên bản](https://github.com/tranthangminh/maya-tools/releases)

## Cài đặt

- **Kéo thả:** kéo `Drag this into Maya to Install.mel` vào viewport Maya.
- **Chỉ MayaTools:** chạy `Install maya tools by max.bat`.
- **Kèm shelf:** đóng Maya rồi chạy `Install all scripts.bat`.

## Tài liệu

| File | Nội dung |
| :--- | :--- |
| [MayaTools/_Docs/README.md](MayaTools/_Docs/README.md) | Cấu trúc, luồng chạy, quy tắc |
| [MayaTools/_Docs/CHANGELOG.md](MayaTools/_Docs/CHANGELOG.md) | Lịch sử cập nhật |
| [MayaTools/_Docs/TEST-CHECKLIST.md](MayaTools/_Docs/TEST-CHECKLIST.md) | Cần chạy thử gì trong Maya |

## Phát hành

Push lên `main` thì GitHub tự đóng gói, thay bản `dev`, và tạo bản nháp Release cho ngày mới nhất trong CHANGELOG, ví dụ `v2026.12.25`. Muốn đóng gói trên máy thì chạy `Pack Maya Tools zip.bat`.
