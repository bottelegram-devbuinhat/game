# 07 — RENDER BẰNG MÔ HÌNH VÀ KIỂM KẾT QUẢ

> **Dude Chaos Wars** · lô **185 ảnh** đã render bằng mô hình ảnh. File này không còn là danh sách
> nhiệm vụ dựng hình — nó là **quy trình render lại** và **bộ kiểm** để người sau biết cái nào đúng,
> cái nào phải làm lại, và lấy gì làm bằng chứng.
>
> Danh sách 185 khối prompt nằm ở `02`–`06`. Quy ước nền, khung, đặt tên, gate nằm ở `00`.
> Bản spec dựng hình 3D cũ (12.848 dòng, Blender MCP) đã bỏ khỏi pack; vẫn tra được trong git ở
> commit `0c22104` nếu có việc cần đối chiếu.

---

## 1. Phạm vi: cái gì coi như đã xong, cái gì chưa

| Trạng thái | Nghĩa | Được làm gì |
|---|---|---|
| **RENDERED** | ảnh đã có, đã đặt đúng tên | Chỉ kiểm. Không render lại nếu không FAIL |
| **REDO** | ảnh có nhưng trượt cổng | Render lại đúng 1 mục, đổi 1 biến mỗi lần |
| **MISSING** | chưa có file | Render từ khối prompt tương ứng |
| **FAIL** | đã thử ≥ 3 lần vẫn trượt | Ghi FAIL + lý do, không tự nhận PASS |

Luật: **không render lại cái đã PASS**. Mỗi lần render lại là một lần có thể hỏng thứ đang tốt.

---

## 2. Cách render

### 2.1 Chốt mô hình và tham số trước khi render mục đầu tiên

- **Một mô hình cho cả lô.** Không trộn hai mô hình trong cùng một bước — màu và độ nét sẽ lệch,
  ghép vào game thấy ngay.
- **Seed cố định theo số hiệu mục:** `seed = 1000 + số ID`. Cùng ID luôn ra cùng ảnh, tái lập được.
- **Ghi tham số vào log** ngay từ ảnh đầu: tên mô hình, phiên bản, steps, CFG/guidance, sampler,
  độ phân giải. Không ghi = không ai tái lập được, và tao không tin là đã chạy.
- **Một ảnh = một lần gọi.** Cấm nhồi 2 mục vào một prompt để "tiết kiệm lượt".

### 2.2 Ghép prompt: copy nguyên khối, không viết lại

1. Mở đúng file bước (`02`–`06`), tìm dòng `### NNN · Tên`.
2. Copy **nguyên khối** từ dòng đó tới `###` kế tiếp — gồm cả phần âm bản, đuôi chuẩn, ghi chú
   khung nếu có.
3. Không rút gọn, không dịch, không thêm câu mô tả mới, không đổi thứ tự từ khoá.
4. Nếu khối có ghi khung riêng thì dùng đúng khung đó; không có thì theo mục 2.3.

Sai ở bước này là hỏng cả ảnh: prompt bị viết lại = ảnh khác bản đã duyệt.

### 2.3 Khung ảnh

| Loại | Kích thước | Ghi chú |
|---|---|---|
| Nhân vật, phương tiện, súng, công trình, nội thất | `1536x1024` | ba hướng nhìn trong một ảnh nếu khối yêu cầu |
| Chi tiết rời (bàn tay, chân, phụ kiện nhỏ) | `512x512` | một vật, một hướng |
| VFX, UI, texture | theo khối | giữ đúng tỉ lệ đã ghi trong khối |

Không tự đổi tỉ lệ để "vừa màn hình". Khung lệch là key nền sai và cắt cụt chi tiết.

### 2.4 Nền và alpha

- Nền **trắng phẳng `#FFFFFF`**, không gradient, không caro, không bóng đổ, không sàn.
- Key nền sang alpha bằng **flood fill từ viền** (không phải "chọn màu trắng toàn ảnh" — sẽ ăn vào
  chi tiết trắng bên trong vật).
- Giữ **hai bản**: `PNG` gốc (còn nền, để kiểm lại) và `WebP` có alpha (bản nộp).
- Không nền trong suốt giả bằng cách vẽ ô caro — đó là lỗi nặng nhất của lô trước.

### 2.5 Tên file và gói nộp

```
NNN Tên.webp          # 001 Dude mặc định.webp
```

- Số 3 chữ số đúng như trong khối, một dấu cách, tên giữ nguyên dấu tiếng Việt.
- Đóng gói theo bước: `buoc_01.zip` … `buoc_05.zip`, trong zip phẳng (không lồng thư mục con).

### 2.6 Log render (bắt buộc, JSONL, một dòng một ảnh)

```json
{"id": 122, "file": "122 Súng lục 9mm.webp", "model": "<tên model>", "seed": 1122,
 "steps": 30, "cfg": 4.5, "size": "1536x1024", "status": "PASS", "note": ""}
```

`status` chỉ nhận `PASS` / `REDO` / `FAIL`. Không có log thì lô đó coi như **chưa làm**.

---

## 3. Kiểm — 12 cổng, chạy sau mỗi ảnh

| Cổng | Kiểm cái gì | Cách đo | PASS khi |
|---|---|---|---|
| **G1** | Đủ số, đúng tên | script đếm file so với danh sách ID | đủ 185, tên khớp 100% |
| **G2** | Kích thước | `identify` / `PIL.size` | đúng bảng 2.3 |
| **G3** | Nền sạch | đếm % pixel không-alpha ở 4 viền ngoài | viền trắng ≥ 98% trước khi key |
| **G4** | Không chữ, số đo, watermark | nhìn ảnh ở 100% + quét vùng chữ | không có ký tự nào |
| **G5** | Không caro / ô vuông / lưới | nhìn vùng nền và vùng vật | nền một màu, không hoa văn lạ |
| **G6** | Đúng một vật | đếm vật thể chính | 1 vật, không thêm người/cây/cảnh |
| **G7** | Khớp hình dáng ảnh gốc | so silhouette / tỉ lệ các khối lớn | lệch ≤ 10% chiều cao, các khối lớn đúng chỗ |
| **G8** | Đúng vật liệu, màu chủ đạo | so bảng màu chính với ảnh gốc | không lệch tông, không đổi chất liệu |
| **G9** | Không gizmo, dây, trục, khung dây | nhìn 4 góc và giữa | sạch |
| **G10** | Không cắt cụt | kiểm vật có chạm viền khung | cách viền ≥ 2% cạnh |
| **G11** | File mở được, alpha đúng | mở bằng engine/trình xem, kiểm quầng trắng | không quầng, không viền trắng cứng |
| **G12** | Log khớp thực tế | số dòng log = số file có thật | khớp, không dòng mồ côi |

Cổng nào cũng phải có **bằng chứng** (số đo hoặc ảnh chụp vùng lỗi). "Tao nhìn thấy ổn" không phải
bằng chứng cho G1, G2, G3, G12.

---

## 4. Đo bằng code (chép được, chạy trước khi tin mắt)

```python
from PIL import Image
import json, pathlib

def check(path, expect):
    im = Image.open(path); w, h = im.size
    ok_size = f"{w}x{h}" == expect["size"]
    has_alpha = im.mode in ("RGBA", "LA")
    border_white = None
    if im.mode != "RGBA":
        g = im.convert("L"); px = g.load()
        edge = [px[x, 0] for x in range(w)] + [px[x, h-1] for x in range(w)] \
             + [px[0, y] for y in range(h)] + [px[w-1, y] for y in range(h)]
        border_white = round(100.0 * sum(1 for v in edge if v >= 250) / len(edge), 2)
    return {"file": pathlib.Path(path).name, "size_ok": ok_size, "alpha": has_alpha,
            "border_white_pct": border_white}
```

Ngưỡng đọc kết quả:

- `size_ok = False` → G2 FAIL, render lại đúng khung.
- `border_white_pct < 98` (bản còn nền) → G3 FAIL: có gradient, caro hoặc vật chạm viền.
- `alpha = False` ở bản `.webp` nộp → G11 FAIL: chưa key nền.

Đếm tổng cả lô:

```bash
ls *.webp | wc -l                                  # phải ra đúng số mục của bước
grep -c '"status": "PASS"' render_log.jsonl        # số PASS thật
grep -c '"status": "FAIL"' render_log.jsonl        # số phải xử lý tay
```

---

## 5. Khi ảnh trượt cổng

Phân loại trước khi sửa, vì mỗi nhóm sửa một kiểu:

| Nhóm lỗi | Dấu hiệu | Sửa gì (mỗi lần đổi **một** biến) |
|---|---|---|
| Nền | caro, gradient, bóng đổ, sàn | thêm âm bản nền, bỏ từ khoá "studio/floor/shadow" |
| Chữ | caption, số đo, nhãn | thêm âm bản chữ; cấm mọi từ gợi ý bảng/sơ đồ |
| Nội dung | sai vật, thêm cảnh, sai chất liệu | cắt bớt từ khoá mô tả cảnh, giữ đúng danh từ chính |
| Hình học | mất chi tiết, cắt cụt, lệch tỉ lệ | đổi khung hoặc tăng trọng số phần "toàn thân" |

Quy tắc: tối đa **3 lần** cho một mục. Quá 3 lần vẫn trượt → ghi `FAIL` + nhóm lỗi + ảnh minh chứng,
đi tiếp. Không sửa prompt gốc trong `02`–`06` để hợp thức hoá ảnh hỏng.

---

## 6. Nếu mục đó là tài sản 3D (không render bằng mô hình ảnh)

Kiểm tối thiểu, đủ để loại hàng hỏng:

- Trục và scale: `+Y` lên khi export, scale `1.0`, không xoay lẻ.
- Gốc toạ độ đúng loại (nhân vật giữa hai bàn chân, xe ở mặt đất, súng ở chuôi).
- Poly trong budget của nhóm, sau khi triangulate; modifier đã apply.
- Số material và texture trong budget; không bake bóng/AO vào albedo.
- Bộ phận chuyển động là mesh rời đúng tên (`*_Wheel`, `*_Slide`, `*_Door`).
- Mở trong Unity: không lỗi import, không mất UV, không material hồng.

---

## 7. Gate đóng lô (đủ 7/7 mới được báo xong)

1. Đủ số mục của bước, tên file khớp 100%.
2. Không còn `REDO` nào chưa chạy lại.
3. Mọi `FAIL` đều có lý do + ảnh minh chứng trong log.
4. Không ảnh nào còn nền caro/gradient; bản nộp có alpha.
5. Không ảnh nào có chữ, số đo, gizmo.
6. `render_log.jsonl` khớp từng file thật, không dòng mồ côi.
7. Zip `buoc_NN.zip` mở được, đúng danh sách, không file lạc.

Báo cáo cuối lô chỉ gồm: tổng mục, PASS, REDO, FAIL, tên file FAIL, và tên mô hình + tham số đã dùng.

---

## 8. Luật cứng

- **Không bịa PASS.** Ảnh chưa mở ra nhìn thì chưa kiểm.
- **Không sửa prompt gốc** trong `02`–`06` cho khớp ảnh đã render.
- **Không gộp hai mục vào một ảnh**, không cắt ảnh một mục thành nhiều file.
- **Không đổi mô hình giữa lô** khi chưa ghi lý do vào log.
- **Không xoá log** để làm đẹp báo cáo.
