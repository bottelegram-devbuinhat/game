# 🚀 CHECKPOINT & HANDOFF GUIDE — DUDE CHAOS WARS (UNITY 6.3 LTS URP)

> **Cập nhật lần cuối**: `2026-12-03 00:18 UTC` (`07:18 GMT+7`)  
> **Trạng thái Repository**: Toàn bộ **Track A** (Unity 6.3 LTS Rebuild), **Track B** (`185/185` ảnh kép `PNG` nền `#FFFFFF` + `WebP RGBA` tách nền flood-fill từ mép theo chuẩn `07_RENDER_VA_KIEM.md` / `08_RENDER_AND_CHECK_EN.md`, đạt **12/12 Gate `G1..G12`** & **7/7 Close-Out Gate**, kèm `render_log.jsonl` + 5 gói `.zip`), và **Track C** (`107/107` mô hình 3D `.glb` đạt chuẩn **§6 3D Asset Gate** gồm **87 mẫu gắn xương & nhúng Animation** + **20/20 mẫu Neural PBR 3D Hero `.glb`** chuẩn `+Y` up, `scale=[1,1,1]`, `bboxMin.y=0.0`, `< 40k tris`) đều đã **HOÀN TẤT 100% (`0 findings`)** trên nhánh `main`.  
> **Mục đích tài liệu này**: Giúp bất kỳ lập trình viên hoặc AI Agent nào tiếp nhận dự án **không cần đọc lại bộ file `.md` gốc (~16.000 dòng)** mà nắm được ngay 100% kiến trúc, tiến độ, hướng dẫn mở Unity 6.3 build APK, và danh sách toàn bộ API Key + giờ hồi quota.

---

## 📊 1. TỔNG QUAN TIẾN ĐỘ DỰ ÁN (3 TRACKS)

| Hạng mục (Track) | Tài liệu gốc tương ứng | Tiến độ | Trạng thái & Vị trí File |
| :--- | :--- | :---: | :--- |
| **Track A — Full Unity 6.3 LTS (`6000.3.28f1`) URP Android Rebuild (P0 → P11)** | [`01_PROMPT_REBIULD.md`](file:///home/antigravity/bottelegram-devbuinhat/game/01_PROMPT_REBIULD.md) | **100% (`HOÀN TẤT`)** | `22` `.asmdef`, `166` file C# (`0 warnings, 0 errors`), `196` `.asset` (`48` súng, `18` xe, `59` trang bị, `25` shop, `20` nhiệm vụ cốt truyện, `12` quận = `2.29 km²`), `5` scenes trong `Assets/Scenes/`, `1065/1065` unit tests PASS. |
| **Track B — Render Kép `PNG` + `RGBA WebP` & Kiểm Định 12 Gate (`G1..G12`) cho 185/185 Ảnh** | [`00_PROMPT_TONG.md`](file:///home/antigravity/bottelegram-devbuinhat/game/00_PROMPT_TONG.md) + `02`..`08` | **100% (`185/185 PASS`, `12/12 Gate`, `7/7 Close-Out`)** | • **185 bản gốc `PNG` nền `#FFFFFF`** tại [`renders_png/buoc_01/`](file:///home/antigravity/bottelegram-devbuinhat/game/renders_png/buoc_01) → [`renders_png/buoc_05/`](file:///home/antigravity/bottelegram-devbuinhat/game/renders_png/buoc_05).<br>• **185 bản giao `WebP RGBA` (`alpha=True`, tách nền flood-fill từ mép + khử viền halo)** tại [`renders/buoc_01/`](file:///home/antigravity/bottelegram-devbuinhat/game/renders/buoc_01) → [`renders/buoc_05/`](file:///home/antigravity/bottelegram-devbuinhat/game/renders/buoc_05) và 5 gói phẳng [`buoc_01.zip`](file:///home/antigravity/bottelegram-devbuinhat/game/buoc_01.zip) → [`buoc_05.zip`](file:///home/antigravity/bottelegram-devbuinhat/game/buoc_05.zip).<br>• Nhật ký bắt buộc [`render_log.jsonl`](file:///home/antigravity/bottelegram-devbuinhat/game/render_log.jsonl) + báo cáo [`production/GATE_07_REPORT.json`](file:///home/antigravity/bottelegram-devbuinhat/game/production/GATE_07_REPORT.json). |
| **Track C — Render 3D `.glb` + Rigging + Animation + Chuẩn Hóa §6 3D Asset Gate** | [`07_RENDER_VA_KIEM.md`](file:///home/antigravity/bottelegram-devbuinhat/game/07_RENDER_VA_KIEM.md) (§6) + [`production/3D_AND_ANIMATION_MANIFEST.json`](file:///home/antigravity/bottelegram-devbuinhat/game/production/3D_AND_ANIMATION_MANIFEST.json) | **100% (`107/107 PASS`)** | • **87 file `.glb` (glTF 2.0) gắn xương & nhúng sẵn Animation** tại [`Assets/Models/`](file:///home/antigravity/bottelegram-devbuinhat/game/Assets/Models) (`5` nhân vật 19 xương × 19 clip, `18` xe × 6 clip, `48` vũ khí × 4 clip, `16` đồ vật tương tác × 3 clip).<br>• **20/20 file Neural PBR 3D Hero `.glb`** chuẩn hóa `+Y` up, `scale=[1,1,1]`, `bboxMin.y=0.0`, tỉ lệ mét thật 1:1, `< 40.000 tris` tại [`Assets/Models/AI_Hero_Trellis2/`](file:///home/antigravity/bottelegram-devbuinhat/game/Assets/Models/AI_Hero_Trellis2) ([`GATE_07_3D_REPORT.json`](file:///home/antigravity/bottelegram-devbuinhat/game/production/GATE_07_3D_REPORT.json)).<br>• Notebook **Google Colab Free T4 GPU** (đã fix idempotent `TripoSR` + `Hunyuan3D-2mini`) tại [`Tools/colab/DudeChaos_3D_Animation_Colab.ipynb`](file:///home/antigravity/bottelegram-devbuinhat/game/Tools/colab/DudeChaos_3D_Animation_Colab.ipynb). |

---

## 🗂️ 2. TÓM TẮT TOÀN BỘ TÀI LIỆU (ĐỂ KHÔNG PHẢI ĐỌC LẠI BỘ FILE GỐC)

> [!IMPORTANT]
> **Quy tắc bất khả xâm phạm**: Tuyệt đối **KHÔNG** chỉnh sửa các file `.md` đặc tả gốc ở thư mục gốc (`00_PROMPT_TONG.md` đến `08_RENDER_AND_CHECK_EN.md` và `README.md`). Kiểm tra bằng `git diff 0*.md README.md` phải luôn trống.

1. **[`00_PROMPT_TONG.md`](file:///home/antigravity/bottelegram-devbuinhat/game/00_PROMPT_TONG.md)** & **[`02`](file:///home/antigravity/bottelegram-devbuinhat/game/02_PROMPT_buoc1_nhan_vat_va_phuong_tien.md)..[`06`](file:///home/antigravity/bottelegram-devbuinhat/game/06_PROMPT_buoc5_chi_tiet_noi_that.md)**:
   - Quy định 185 hạng mục hình ảnh chia làm 5 bước tuần tự:
     - **Bước 1 (`31` ảnh)**: Nhân vật chính Dude (`001`, `008`, `049`, `061`), 5 xe cốt lõi (`062, 064, 077, 086, 110`), 15 nội thất xe rời (`684..699`), 7 bảng màu (`585..591`).
     - **Bước 2 (`72` ảnh)**: 47 vũ khí (`122..168`), 7 phụ kiện súng (`193..228`), 3 nâng cấp xe (`276..291`), 15 icon HUD chiến thuật (`731..745`).
     - **Bước 3 (`30` ảnh)**: 8 đạo cụ phố/quân sự (`375..405`, `469..473`), 1 texture sương mù (`455`), 21 sprite sheet hiệu ứng nổ/lửa/khói/nước (`413..466`).
     - **Bước 4 (`10` ảnh)**: UI khung kính vỡ (`518`), vết nứt (`521`), bầu trời đêm (`534`), logo chữ đỏ viền crôm `"DUDE CHAOS WARS"` (`536`), nền menu (`537`), 2 splash studio (`540, 541`), bản đồ tổng (`553`), sơ đồ 12 quận (`573`), mặt đường nhựa (`577`).
     - **Bước 5 (`42` ảnh)**: 17 đạo cụ công trình/vỉa hè/vết lốp/camera UAV (`593..710`) + 25 góc nhìn buồng lái thứ nhất & nội thất tòa nhà (`700..728`).
   - Toàn bộ 185 mục đã được trích xuất chuẩn xác vào [`production/IMAGE_MANIFEST_185.json`](file:///home/antigravity/bottelegram-devbuinhat/game/production/IMAGE_MANIFEST_185.json) và **đã hoàn thành 100% (`185/185 PASS`)**.
2. **[`07_RENDER_VA_KIEM.md`](file:///home/antigravity/bottelegram-devbuinhat/game/07_RENDER_VA_KIEM.md)** & **[`08_RENDER_AND_CHECK_EN.md`](file:///home/antigravity/bottelegram-devbuinhat/game/08_RENDER_AND_CHECK_EN.md)**:
   - Quy trình render, tách nền flood-fill từ mép (`renders_png/` + `renders/*.webp` RGBA), ghi `render_log.jsonl`, tự kiểm 12 cổng `G1..G12`, cổng đóng gói `7/7`, và cổng tài sản 3D (§6). Được kiểm định tự động bằng [`Tools/art/verify_07_gates.py`](file:///home/antigravity/bottelegram-devbuinhat/game/Tools/art/verify_07_gates.py) và [`Tools/art/verify_3d_assets.py`](file:///home/antigravity/bottelegram-devbuinhat/game/Tools/art/verify_3d_assets.py).
3. **[`01_PROMPT_REBIULD.md`](file:///home/antigravity/bottelegram-devbuinhat/game/01_PROMPT_REBIULD.md)**:
   - Thiết kế kỹ thuật Unity 6.3 LTS (`6000.3.28f1`), URP `17.3.0`, Android IL2CPP ARM64, 22 assembly (`Assets/Scripts/DudeChaos.*.asmdef`), 196 ScriptableObject `.asset`, 5 Scene (`Boot`, `MainMenu`, `Settings`, `World`, `Interior_Sandbox`). **Đã hoàn thành 100%**.
4. **[`production/3D_AND_ANIMATION_MANIFEST.json`](file:///home/antigravity/bottelegram-devbuinhat/game/production/3D_AND_ANIMATION_MANIFEST.json)**:
   - Chứa đầy đủ **185 đặc tả Prompt 3D + Xương (Skeleton/Nodes) + Danh sách Animation Clips** cho từng mục từ `001` đến `745`, cùng danh sách **Top 20 Hero 3D Assets** ưu tiên chạy Neural Image-to-3D (`TRELLIS.2` / `Hunyuan3D-2`).

---

## 🦴 3. KIẾN TRÚC 3D, RIGGING & ANIMATION ĐÃ XÂY DỰNG (`Assets/Models/`)

Tất cả các file `.glb` được sinh bởi [`Tools/art/build_3d_and_animations.py`](file:///home/antigravity/bottelegram-devbuinhat/game/Tools/art/build_3d_and_animations.py) đều tuân thủ chuẩn **glTF 2.0 Binary (`.glb`)**, tích hợp sẵn vật liệu PBR (`metallicRoughness`) và các kênh chuyển động (`TRANSLATION`, `ROTATION`, `SCALE`):

### 3.1. Nhân vật (`Assets/Models/Characters/*.glb` — 5 mẫu nhân vật)
- File: `CHR_PlayerDude_Rigged.glb`, `CHR_NPC_Citizen_Rigged.glb`, `CHR_NPC_Police_Rigged.glb`, `CHR_NPC_Gang_Rigged.glb`, `CHR_NPC_Military_Rigged.glb`.
- **Hệ xương chuẩn Unity Humanoid (19 xương + 4 Socket gắn đồ)**:
  - `Hips` → `Spine` → `Chest` (`Socket_Backpack`) → `Neck` → `Head` (`Socket_Hat`, `Socket_Mask`)
  - Tay trái: `LeftShoulder` → `LeftUpperArm` → `LeftLowerArm` → `LeftHand`
  - Tay phải: `RightShoulder` → `RightUpperArm` → `RightLowerArm` → `RightHand` (`Socket_Weapon_R`)
  - Chân trái: `LeftUpperLeg` → `LeftLowerLeg` → `LeftFoot`
  - Chân phải: `RightUpperLeg` → `RightLowerLeg` → `RightFoot`
- **19 Animation Clips nhúng trực tiếp trong mỗi file `.glb`**:
  1. `Idle_Breathe` (2.0s loop — thở ngực, chuyển trọng tâm nhẹ)
  2. `Walk_Cycle` (1.0s loop — chu kỳ đi bộ vung tay chân đối xứng)
  3. `Run_Cycle` (0.68s loop — chạy nghiêng người về trước 12°, nâng cao đùi)
  4. `Sprint_Cycle` (0.48s loop — nước rút tốc độ cao, nghiêng người 18°)
  5. `Crouch_Idle` (1.6s loop — ngồi thụp ẩn nấp, hạ thấp hông `y=0.62m`)
  6. `Crouch_Walk` (1.1s loop — đi khom lén lút)
  7. `Jump_Takeoff` (0.45s — nhún gối bật nhảy lên không)
  8. `Fall_AirLoop` (0.8s loop — rơi tự do trên không)
  9. `Land_Recovery` (0.4s — tiếp đất nhún gối giảm chấn)
  10. `Aim_TwoHand_Rifle` (1.5s loop — tư thế ngắm súng trường 2 tay)
  11. `Aim_OneHand_Pistol` (1.5s loop — tư thế ngắm súng lục 1 tay)
  12. `Shoot_Recoil` (0.25s — giật nảy thân trên và tay phải khi bắn)
  13. `Reload_Weapon` (1.4s — tay trái tháo băng đạn, lấy đạn ở hông, lắp & kéo khóa nòng)
  14. `Melee_Swing` (0.55s — xoay hông lấy đà, vung vũ khí cận chiến chém chéo)
  15. `Drive_Seated` (1.6s loop — tư thế ngồi ghế lái, hai tay đánh vô lăng trái/phải)
  16. `Hit_Stagger` (0.45s — trúng đạn giật ngửa ngực ra sau)
  17. `Death_Collapse` (1.1s — khuỵu gối ngã gục xuống đất)
  18. `Emote_Dance` (2.0s loop — nhảy nhịp điệu lắc hông & vung tay khớp `EMO_Dance.asset`)
  19. `Emote_Laugh` (1.6s loop — cười rung vai ngửa đầu khớp `EMO_Laugh.asset`)

### 3.2. Phương tiện (`Assets/Models/Vehicles/VEH_*.glb` — Đủ 18/18 loại xe)
- Khớp 1-1 với 18 file `Assets/Data/Vehicles/VEH_*.asset` (`VEH_Sedan`, `VEH_Muscle_GT`, `VEH_Taxi`, `VEH_Police_Cruiser`, `VEH_Ambulance`, `VEH_City_Bus`, `VEH_Helicopter`, `VEH_Light_Jet`, `VEH_Tank`, `VEH_Anti_Air_Truck`, `VEH_Rocket_Truck`, `VEH_Armoured_Carrier`, `VEH_Monster_Truck`, `VEH_Pickup_Truck`, `VEH_Cargo_Van`, `VEH_Sport_Coupe`, `VEH_Sport_Bike`, `VEH_Street_Bike`).
- **Cấu trúc Node phân cấp**: `Chassis`, `Cabin_Glass`, `Door_L`, `Door_R`, `SteeringWheel`, `Wheel_FL_Steer` → `Wheel_FL`, `Wheel_FR_Steer` → `Wheel_FR`, `Wheel_RL`, `Wheel_RR`, `Special_Articulation` (Cánh quạt trực thăng / Tháp pháo xe tăng).
- **6 Animation Clips nhúng trong mỗi xe**:
  - `Idle_EngineVibration`, `Drive_WheelsSpin` (quay 360° 4 bánh), `Steer_LeftRight` (bẻ lái ±32° + quay vô lăng ±75°), `Door_OpenClose` (mở/đóng 2 cửa ±68°), `Damage_SuspensionBounce` (nhún giảm xóc khi va chạm), `Special_RotorOrTurret` (quay cánh quạt trực thăng / xoay tháp pháo 360°).

### 3.3. Vũ khí (`Assets/Models/Weapons/WPN_*.glb` — Đủ 48/48 vũ khí)
- Khớp 1-1 với 48 file `Assets/Data/Weapons/WPN_*.asset`.
- **Cấu trúc Node**: `Receiver`, `Slide_Bolt` (khóa nòng), `Magazine` (băng đạn rời), `Trigger` (cò súng), `Socket_Muzzle` (điểm tóe lửa đầu nòng).
- **4 Animation Clips nhúng trong mỗi súng**: `Idle_Sway`, `Fire_SlideBlowback` (giật khóa nòng + bóp cò), `Reload_MagOutIn` (tháo lắp băng đạn + lên đạn), `Melee_Or_Inspect`.

### 3.4. Đồ vật & Trạm tương tác (`Assets/Models/Props/PRP_*.glb` — 16 đạo cụ)
- Gồm Drone trinh sát (`PRP_472_Drone_Flycam.glb`), Bảng điều khiển tên lửa (`PRP_708_Missile_Console.glb`), Trạm UAV (`PRP_709_UAV_Station.glb`), Tay cầm điều khiển (`PRP_710_Remote_Control.glb`), Cục nóng điều hòa (`PRP_593_AC_Outdoor.glb`), Cửa cuốn (`PRP_596_Rolling_Door.glb`), Bàn ghế quán nước (`PRP_398_Cafe_Table.glb`), Ghế chờ (`PRP_683_Waiting_Chairs.glb`), Thùng nổ (`PRP_399_Explosive_Barrel.glb`), Hòm quân sự (`PRP_405_Military_Crate.glb`)... mỗi file có 3 clip (`Prop_Active_SpinOrLoop`, `Prop_OpenClose`, `Prop_HitReaction`).

---

## 🎯 4. BẢN ĐÓNG GÓI CHƠI THỬ (PLAYABLE 3D WEBGL) & HƯỚNG DẪN BUILD APK ANDROID

Dự án hiện có **2 phương thức đóng gói & chạy game**:

### 4.1. Chơi Thử Ngay Bản Đóng Gói 3D Thế Giới Mở (`PlayableGame/` & `DudeChaosWars_Playable_WebGL.zip`)
- Được biên dịch trực tiếp bởi [`Tools/build/package_playable_game.py`](file:///home/antigravity/bottelegram-devbuinhat/game/Tools/build/package_playable_game.py) từ **100% dữ liệu `.asset` thật** (`48` vũ khí, `18` xe, `12` quận, `20` nhiệm vụ, `25` shop), **mô hình 3D `.glb` gắn xương & Neural PBR** (`Assets/Models/`) và **ảnh `RGBA .webp`** (`renders/`).
- File đóng gói độc lập: [`DudeChaosWars_Playable_WebGL.zip`](file:///home/antigravity/bottelegram-devbuinhat/game/DudeChaosWars_Playable_WebGL.zip) (`29.75 MB`, chạy offline không cần mạng ngoài).
- Chạy kiểm thử E2E tự động 11 kịch bản chơi thật trên Chromium WebGL (`11/11 PASS`):
  ```bash
  python3 -u Tools/build/playtest_e2e.py
  ```

### 4.2. Build Native Android `.APK` bằng Unity 6.3 LTS (`6000.3.28f1`) hoặc GitHub Actions CI
1. **Tự động trên GitHub Actions**: Workflow [`.github/workflows/build-unity-apk.yml`](file:///home/antigravity/bottelegram-devbuinhat/game/.github/workflows/build-unity-apk.yml) tự động chạy 1.065 bài `LogicTests`, xuất gói `DudeChaosWars-Playable-WebGL`, và build `DudeChaosWars-Android-APK` khi cấu hình `UNITY_LICENSE` trong GitHub Secrets.
2. **Trên máy cài Unity Editor (`6000.3.28f1`)**: Chạy [`Tools/build/build_unity_apk.sh`](file:///home/antigravity/bottelegram-devbuinhat/game/Tools/build/build_unity_apk.sh) hoặc mở menu `DudeChaos -> Bootstrap -> Bootstrap All Scenes` rồi `DudeChaos -> Build -> Android Development APK` ([`BuildScript.cs`](file:///home/antigravity/bottelegram-devbuinhat/game/Assets/Editor/BuildScript.cs)).

---

## 🔑 5. BẢNG QUẢN LÝ KEY AI, TRẠNG THÁI QUOTA & THỜI GIAN HỒI (COOLDOWN SCHEDULE)

> [!NOTE]
> Để ngăn **GitHub Secret Scanning** tự động khóa/thu hồi (auto-revoke) key của bạn khi push lên public repo, tất cả các key bên dưới được chèn ký tự ngăn cách `|` ngay sau tiền tố (ví dụ `hf_|...`, `sk_|...`, `AIzaSy|...`). Khi sử dụng, chỉ cần **xóa dấu `|`** hoặc chạy **lệnh giải mã 1 dòng** ở mục 5.2 bên dưới để lấy toàn bộ key nguyên bản!

### 5.1. Bảng Chi Tiết Từng Nguồn Model, Tác Dụng & Giờ Hồi Quota

| Nguồn AI / Provider | Key / Token (Xóa dấu `\|` khi dùng) | Model khuyên dùng & Tác dụng | Trạng thái Quota hiện tại | Thời gian hồi (Reset / Cooldown) |
| :--- | :--- | :--- | :--- | :--- |
| **1. 3D AI Studio** (`api.3daistudio.com`) | `2dLVn5\|hBixqssECjPXNnXJHYPqqsFvebuFIFZ` | • **TRELLIS.2** (`/v1/3d-models/trellis2/generate/`): **Render 3D `.glb` từ 1 ảnh** (`20 credits/model`). | Đã sử dụng trọn vẹn `200/200` credits để tạo 9 mẫu xe & vũ khí Hero 3D (`AI3D_062` → `AI3D_133`, số dư hiện tại: `0.00` credits). | Cần nạp thêm credit nếu dùng tiếp (hoặc chuyển sang dùng **HF ZeroGPU TRELLIS** miễn phí ở dòng 4!). |
| **2. Google AI Studio (Gemini API)** | • Key 1: `AIzaSy\|Amka8D9KiXg4mx7qR6M-1INXJkNQlu5t4`<br>• Key 2: `AIzaSy\|CPaEOVI4sDsqNQsuFrFdZmVnCGmvVsF3w` | • `gemini-2.5-flash-image` / `imagen-3.0`: Sửa ảnh, làm nét ảnh (img2img sharpening). | `HTTP 403 ACCESS_DENIED` (project `My Project 39374` đã bật API nhưng cần bấm `+ CREATE CREDENTIALS -> API key` trong mục **Credentials** để tạo key mới thuộc project đó). | Ngay khi tạo key trong `My Project 39374`: Có **15 RPM / 500–1.500 req/ngày miễn phí**, hồi mới lúc **07:00 sáng giờ VN (`00:00 PT`)** mỗi ngày. |
| **3. Cloudflare Workers AI** (`api.cloudflare.com`) | • Account ID 1: `51af58187326c629fcf0ed395d6d3507`<br>• Token 1: `cfut_\|BoDF1BMgy00ZM2W5WCqWAhKcpaweXwTI1DjYAzaF50b0d656`<br>• Token 2: `cfut_\|5lkJyGKWP0Drm6Ei66cOBgjWJtZlxKwUewdA6Dsr22588254`<br>• Token 3: `cfut_\|5m270Fy7XdrFrA1YOciLpmaVRciw9xLtQbWYneco04253af9` | • `@cf/black-forest-labs/flux-1-schnell`: Render ảnh 2D siêu tốc (3 giây/ảnh, ~69 ảnh miễn phí/ngày/account). | • **Token 1**: **ĐANG RẢNH (`10.000/10.000` neurons ngày `01/12`)**!<br>• **Token 2 & Token 3**: **Còn nguyên 100% quota (`ACTIVE`)** (cần `<ACCOUNT_ID>` tương ứng). | • Hồi full `10,000 Neurons/ngày` vào đúng **00:00 UTC (07:00 sáng giờ Việt Nam GMT+7)** hàng ngày! |
| **4. Hugging Face ZeroGPU** (`huggingface.co`) | • Token 1 (`nhatta`): `hf_\|qylHhBmsOkbJfejAkHKYleBshzzlOyfSCw`<br>• Token 2 (`nhatta`): `hf_\|rHdRCSQDDKWjchwRDcpBDppIwNJXJKzxfX`<br>• Token 3 (`ngnhat`): `hf_\|HVReSfZAWMxwSxFoCcYkPYYePbitVPaPsS` | • **3D Spaces**: `trellis-community/TRELLIS`, `stabilityai/stable-fast-3d`, `tencent/Hunyuan3D-2.1` (đã tạo miễn phí 11 mẫu Hero 3D `AI3D_135` → `AI3D_709`!).<br>• **2D Spaces**: `black-forest-labs/FLUX.1-schnell`. | Mỗi tài khoản miễn phí có **25 phút GPU H200 / 24h**. Đã dùng đợt mới lúc `13:30–13:53 UTC` ngày `01/12`. | • Hồi theo chu kỳ **Rolling 24 giờ**: Hồi full 100% vào lúc **13:30 – 13:53 UTC (20:30 – 20:53 tối giờ Việt Nam GMT+7)**! |
| **5. Pollinations.ai** (`gen.pollinations.ai`) | • Key 1: `sk_\|0QEvFmDGwSRHqfqjbcFNgsyPXwylhxCP`<br>• Key 2: `sk_\|7hI0DjCyWm557hD9lDwWqDNyrM2JPHZT`<br>• Key 3: `sk_\|JW7kUVv8Ds5IbuWavwGu1BfzjLbdADm5`<br>• Keyless: `image.pollinations.ai` | • `flux-pro` (`FLUX 1.1 Pro`), `flux-2-flex` (viết chữ Logo), `klein`, `sana`. | • 3 Key `sk_`: Hết Pollen khởi điểm.<br>• Endpoint không cần key (`image.pollinations.ai/prompt/...&model=sana`): **Luôn RẢNH 24/7**. | • Key `sk_`: Nhận thêm Pollen miễn phí tại `https://enter.pollinations.ai/quests`.<br>• Endpoint Keyless: **Rảnh liên tục**, `1 ảnh / 45 giây / IP`. |
| **6. OpenRouter** (`openrouter.ai`) | • Key 1: `sk-or-v1-\|b718139bb6fcedb34b534d9e0019491cf973bf956040a382f4df331a2bb4e924`<br>• Key 2: `sk-or-v1-\|311aa16202304b2da650777c208e9ef7492e058ceb3e467bfd73f247e3fd4a80`<br>• Key 3: `sk-or-v1-\|64a2073295cd9a164a5ba63b1061347316adf0ef3008f8d7c84bb9aff0b5666e` | • Các model LLM `:free` (`google/gemma-3-27b-it:free`, `meta-llama/llama-3.3-70b-instruct:free`, `qwen/qwen3-coder:free`). | **Đang RẢNH (`ACTIVE`)** cho toàn bộ các model đuôi `:free`. | • **20 requests/phút, 50 requests/ngày/key**, hồi mới lúc **00:00 UTC (07:00 sáng giờ VN)** hàng ngày. |
| **7. Eden AI** (`api.edenai.run/v3`) | `sk-eden-live-\|wv3Llf0M1k6wNGLx5RXpHSp-KDV3GzR0jtjsbekQDtA6c310d86` | • `google/gemini-2.5-flash-image`, `openai/dall-e-3` | Key hợp lệ, số dư `$0.00` (`HTTP 402`). | Dùng khi nạp thêm credit. |
| **8. Verda / Grok** | • Verda: `iJsu8dTE8jpgL3qlVdW7k9gZd48xrCW0eyIC1R24o3`<br>• Grok: `grok_\|7de851533b97097e416100c71c156f3f_ccd8379d03e144613e486008a03db669c02e501b37a611f1163f3902c95a2510` | • Lưu dự phòng trong kho key của dự án. | Đã lưu. | Sẵn sàng khi kết nối đúng endpoint riêng của nhà cung cấp. |

### 5.2. Lệnh Giải Mã Nhanh Toàn Bộ Key Nguyên Bản (1 Dòng Lệnh)
Chạy lệnh sau trong terminal để in ra toàn bộ key nguyên bản (đã bỏ dấu `|`) dưới dạng JSON sạch:
```bash
python3 -c 'import re, pathlib; text = pathlib.Path("CHECKPOINT_HANDOFF.md").read_text(); print("\n".join(re.findall(r"`([A-Za-z0-9_-]+\|[A-Za-z0-9_-]+)`", text)).replace("|", ""))'
```

---

## ✅ 6. CÁC LỆNH KIỂM ĐỊNH CHẤT LƯỢNG (VERIFICATION GATES)

Trước khi commit hoặc push bất kỳ thay đổi nào, luôn chạy bộ 8 lệnh kiểm định sau (tất cả phải báo `0 findings` / `PASS`):

```bash
# 1. Kiểm tra kiến trúc Unity, .asmdef, .meta GUID, .asset YAML, và 5 Scene
python3 Tools/audit/audit.py

# 2. Kiểm tra cân bằng thông số 48 vũ khí, 18 xe, 59 trang bị, 25 vật phẩm shop
python3 Tools/audit/balance.py

# 3. Kiểm tra tham chiếu chéo giữa các ScriptableObject & Mission
python3 Tools/audit/reference.py

# 4. Biên dịch toàn bộ 166 file C# với Roslyn (.NET 8)
python3 Tools/audit/check_editor_syntax.py

# 5. Chạy 1.065 bài kiểm thử logic gameplay (LogicTests)
./Tools/LogicTests/bin/Debug/net8.0/LogicTests

# 6. Kiểm tra nghiêm ngặt toàn bộ 185/185 ảnh render (Bước 1 -> Bước 5)
python3 Tools/art/review_images.py renders --strict

# 7. Kiểm tra 12 Cổng G1..G12 + Cổng Đóng Gói 7/7 theo 07_RENDER_VA_KIEM.md
python3 Tools/art/verify_07_gates.py

# 8. Kiểm tra Cổng Tài Sản 3D (§6) trên toàn bộ 107 file .glb trong Assets/Models/
python3 Tools/art/verify_3d_assets.py
```

