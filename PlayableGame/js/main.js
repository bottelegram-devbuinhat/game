import * as THREE from "three";
import { GLTFLoader } from "../vendor/addons/loaders/GLTFLoader.js";
import * as SkeletonUtils from "../vendor/addons/utils/SkeletonUtils.js";
import { SoundEngine } from "./audio.js";
import { OpenWorldBuilder } from "./world.js";

class DudeChaosGame {
  constructor() {
    this.sfx = new SoundEngine();
    this.loader = new GLTFLoader();
    this.texLoader = new THREE.TextureLoader();
    this.clock = new THREE.Clock();

    this.data = null;
    this.world = null;
    this.started = false;
    this.pausedModal = false;
    this.uavMode = false;
    this.firstPersonMode = false;

    // Input state
    this.keys = {};
    this.mouseDown = false;
    this.yaw = 0;
    this.pitch = 0.16;
    this.touchVec = { x: 0, y: 0 };

    // Player & progression state
    this.player = {
      x: 0,
      y: 0,
      z: 10,
      vy: 0,
      onGround: true,
      hp: 100,
      maxHp: 100,
      armor: 50,
      maxArmor: 100,
      cash: 500,
      rep: 0,
      wanted: 0,
      wantedDecayTimer: 0,
      inVehicle: null,
      mesh: null,
      mixer: null,
      actions: {},
      currentAnim: "",
      weaponSocket: null,
      weaponMesh: null,
      emoteTimer: 0,
    };

    // Arsenal state
    this.weapons = [];
    this.equippedIdx = 0;
    this.ammoInMag = 12;
    this.reloading = false;
    this.reloadTimer = 0;
    this.fireCooldown = 0;

    // Dynamic world entities
    this.vehicles = [];
    this.npcs = [];
    this.projectiles = [];
    this.vfxParticles = [];
    this.gltfCache = new Map();

    // Mission state
    this.missionIdx = 0;
    this.missionStage = 0;
    this.missionTimer = 360;
    this.missionsCompleted = 0;

    // Diagnostics
    this.fps = 60;
    this._frameAccum = 0;
    this._frameCount = 0;
    this.loadedGlbCount = 0;
  }

  async init() {
    const resp = await fetch("./data/game_data.json");
    this.data = await resp.json();
    this.weapons = this.data.weapons || [];

    // Default starter loadout indices (9mm Pistol, AK Rifle, Combat Shotgun, Uzi, Rocket Launcher, Katana)
    const starterIds = [
      "wpn_9mm_pistol",
      "wpn_ak_rifle",
      "wpn_combat_shotgun",
      "wpn_uzi",
      "wpn_semi_sniper",
      "wpn_rocket_launcher",
      "wpn_katana",
      "wpn_minigun",
    ];
    this.quickSlots = starterIds
      .map((id) => this.weapons.findIndex((w) => w.weaponId === id))
      .filter((idx) => idx >= 0);
    if (this.quickSlots.length === 0) this.quickSlots = [0];
    this.equippedIdx = this.quickSlots[0];
    this.ammoInMag = this.currentWeapon().magazineSize || 12;

    // Populate UI branding images
    if (this.data.ui?.logo) {
      document.getElementById("menu-logo-img").src = this.data.ui.logo;
    }
    if (this.data.ui?.uavHud) {
      document.getElementById("uav-hud-img").src = this.data.ui.uavHud;
    }

    this.initRenderer();
    this.world = new OpenWorldBuilder(this.scene, this.data, this.loader);
    this.world.build();

    await this.preloadCoreModels();
    this.spawnPlayer();
    this.spawnInitialVehicles();
    this.spawnInitialNPCs();
    this.startMission(0);

    this.bindEvents();
    this.updateWeaponHUD();
    this.updateStatsHUD();

    document.getElementById("loading-fill").style.width = "100%";
    document.getElementById("loading-text").textContent =
      `Sẵn sàng! Đã nạp ${this.data.counts.totalAssets} cấu hình Unity .asset & ${this.loadedGlbCount} mô hình 3D .GLB.`;

    this.animate();
  }

  initRenderer() {
    const container = document.getElementById("game-canvas-container");
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(
      62,
      window.innerWidth / window.innerHeight,
      0.15,
      1400
    );

    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer.setSize(window.innerWidth, window.innerHeight);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.BasicShadowMap;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.18;
    container.appendChild(this.renderer.domElement);

    // Bright multi-angle fill lighting so Neural PBR GLB vehicles & weapons shine on every GPU
    const ambientFill = new THREE.AmbientLight(0xffffff, 0.88);
    const rimFill = new THREE.DirectionalLight(0xdbeafe, 0.95);
    rimFill.position.set(-95, 110, -110);
    this.scene.add(ambientFill);
    this.scene.add(rimFill);

    window.addEventListener("resize", () => {
      this.camera.aspect = window.innerWidth / window.innerHeight;
      this.camera.updateProjectionMatrix();
      this.renderer.setSize(window.innerWidth, window.innerHeight);
    });
  }

  loadGLB(url) {
    if (!url) return Promise.resolve(null);
    if (this.gltfCache.has(url)) return Promise.resolve(this.gltfCache.get(url));
    return new Promise((resolve) => {
      this.loader.load(
        url,
        (gltf) => {
          gltf.scene.traverse((n) => {
            if (n.isMesh && n.material) {
              const mats = Array.isArray(n.material) ? n.material : [n.material];
              for (const mat of mats) {
                if (typeof mat.metalness === "number") {
                  mat.metalness = Math.min(mat.metalness, 0.35);
                }
                if (typeof mat.roughness === "number") {
                  mat.roughness = Math.max(mat.roughness, 0.28);
                }
              }
            }
          });
          this.gltfCache.set(url, gltf);
          this.loadedGlbCount++;
          const pct = Math.min(98, 15 + this.loadedGlbCount * 7);
          const fill = document.getElementById("loading-fill");
          if (fill) fill.style.width = `${pct}%`;
          resolve(gltf);
        },
        undefined,
        () => resolve(null)
      );
    });
  }

  async preloadCoreModels() {
    const urls = [
      this.data.characters?.player,
      this.data.characters?.citizen,
      this.data.characters?.police,
      this.data.characters?.gang,
      this.data.characters?.military,
      this.weapons[this.equippedIdx]?.heroGlb || this.weapons[this.equippedIdx]?.rigGlb,
    ];
    // Preload rigged vehicle bases
    for (const v of this.data.vehicles.slice(0, 6)) {
      urls.push(v.rigGlb);
    }
    await Promise.all(urls.filter(Boolean).map((u) => this.loadGLB(u)));
  }

  currentWeapon() {
    return this.weapons[this.equippedIdx] || {
      weaponId: "wpn_9mm_pistol",
      displayName: "9mm Pistol",
      damage: 22,
      fireRate: 0.22,
      magazineSize: 12,
      reloadTime: 1.5,
      range: 65,
      pellets: 1,
      weaponClass: 0,
    };
  }

  spawnPlayer() {
    const group = new THREE.Group();
    const gltf = this.gltfCache.get(this.data.characters?.player);
    if (gltf) {
      const model = SkeletonUtils.clone(gltf.scene);
      model.traverse((n) => {
        if (n.isMesh) {
          n.castShadow = true;
          n.receiveShadow = true;
        }
        if (n.name === "Socket_Weapon_R" || n.name === "RightHand") {
          this.player.weaponSocket = n;
        }
      });
      group.add(model);
      this.player.mixer = new THREE.AnimationMixer(model);
      for (const clip of gltf.animations || []) {
        this.player.actions[clip.name] = this.player.mixer.clipAction(clip);
      }
      this.playPlayerAnim("Idle_Breathe");
    } else {
      const capsule = new THREE.Mesh(
        new THREE.CapsuleGeometry(0.38, 1.05, 6, 12),
        new THREE.MeshStandardMaterial({ color: 0x2563eb })
      );
      capsule.position.y = 0.9;
      group.add(capsule);
    }

    group.position.set(this.player.x, 0, this.player.z);
    this.scene.add(group);
    this.player.mesh = group;
    this.attachWeaponModel();
  }

  playPlayerAnim(name, loopOnce = false) {
    if (!this.player.mixer || this.player.currentAnim === name) return;
    const next = this.player.actions[name];
    if (!next) return;
    const prev = this.player.actions[this.player.currentAnim];
    if (prev) prev.fadeOut(0.16);
    next.reset();
    next.setLoop(loopOnce ? THREE.LoopOnce : THREE.LoopRepeat, loopOnce ? 1 : Infinity);
    next.clampWhenFinished = loopOnce;
    next.fadeIn(0.16).play();
    this.player.currentAnim = name;
  }

  async attachWeaponModel() {
    if (!this.player.weaponSocket) return;
    if (this.player.weaponMesh) {
      this.player.weaponSocket.remove(this.player.weaponMesh);
      this.player.weaponMesh = null;
    }
    const w = this.currentWeapon();
    const url = w.rigGlb || w.heroGlb;
    const gltf = await this.loadGLB(url);
    if (!gltf || !this.player.weaponSocket) return;
    const mesh = gltf.scene.clone(true);
    mesh.scale.setScalar(0.9);
    this.player.weaponSocket.add(mesh);
    this.player.weaponMesh = mesh;
  }

  spawnVehicleInstance(vehDef, x, z, rotY = 0, aiTraffic = false) {
    const root = new THREE.Group();
    root.position.set(x, 0, z);
    root.rotation.y = rotY;

    const color = new THREE.Color(vehDef.colorHex || "#3b82f6");
    const bodyGroup = new THREE.Group();
    root.add(bodyGroup);

    // Immediate clean vehicle mesh, upgraded asynchronously with Rigged/Neural Hero GLB
    const isTank = vehDef.vehicleId === "veh_tank";
    const isHeli = vehDef.vehicleId === "veh_helicopter";
    const isJet = vehDef.vehicleId === "veh_light_jet";
    const isBike = vehDef.vehicleId.includes("bike");

    const chassis = new THREE.Mesh(
      new THREE.BoxGeometry(isBike ? 0.85 : 2.05, isTank ? 1.35 : 1.05, isBike ? 2.2 : 4.4),
      new THREE.MeshStandardMaterial({ color, roughness: 0.35, metalness: 0.45 })
    );
    chassis.position.y = 0.72;
    chassis.castShadow = true;
    chassis.receiveShadow = true;
    bodyGroup.add(chassis);

    const cabin = new THREE.Mesh(
      new THREE.BoxGeometry(isBike ? 0.6 : 1.78, 0.72, isBike ? 0.8 : 2.2),
      new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.15, metalness: 0.75 })
    );
    cabin.position.set(0, 1.42, -0.2);
    bodyGroup.add(cabin);

    let rotorMesh = null;
    if (isHeli) {
      rotorMesh = new THREE.Mesh(
        new THREE.BoxGeometry(7.5, 0.08, 0.32),
        new THREE.MeshStandardMaterial({ color: 0x0f172a })
      );
      rotorMesh.position.set(0, 2.25, 0);
      root.add(rotorMesh);
    }

    // Police siren bar
    let sirenLight = null;
    if (vehDef.vehicleId === "veh_police_cruiser") {
      const bar = new THREE.Mesh(
        new THREE.BoxGeometry(1.1, 0.18, 0.3),
        new THREE.MeshBasicMaterial({ color: 0xef4444 })
      );
      bar.position.set(0, 1.88, -0.15);
      root.add(bar);
      sirenLight = bar;
    }

    this.scene.add(root);

    const vehObj = {
      def: vehDef,
      mesh: root,
      x,
      y: 0,
      z,
      rotY,
      speed: 0,
      hp: vehDef.maxHealth || 1500,
      maxHp: vehDef.maxHealth || 1500,
      isFlying: isHeli || isJet,
      isTank,
      rotorMesh,
      sirenLight,
      aiTraffic,
      wheels: [],
      alive: true,
    };

    // Load Hero Neural PBR GLB (if available) or Rigged VEH_*.glb
    const glbUrl = vehDef.heroGlb || vehDef.rigGlb;
    this.loadGLB(glbUrl).then((gltf) => {
      if (!gltf || !vehObj.alive) return;
      bodyGroup.clear();
      const m = gltf.scene.clone(true);
      m.traverse((n) => {
        if (n.isMesh) {
          n.castShadow = true;
          n.receiveShadow = true;
        }
        if (n.name && n.name.startsWith("Wheel_")) {
          vehObj.wheels.push(n);
        }
        if (n.name === "Special_Articulation" && isHeli) {
          vehObj.rotorMesh = n;
        }
      });
      bodyGroup.add(m);
    });

    this.vehicles.push(vehObj);
    return vehObj;
  }

  findVehicleDef(id) {
    return (
      this.data.vehicles.find((v) => v.vehicleId === id) || this.data.vehicles[0]
    );
  }

  spawnInitialVehicles() {
    // Parked starter cars right on Downtown Boulevard for Mission 01 ("Steal a car")
    this.spawnVehicleInstance(this.findVehicleDef("veh_sedan"), 4.2, 16, 0.0, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_muscle_gt"), -4.2, 18, Math.PI, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_taxi"), 22, -18, 1.57, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_sport_bike"), -6, 4, 0.8, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_police_cruiser"), 68, -56, 0, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_monster_truck"), -240, -340, 0.4, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_sport_coupe"), -255, -345, -0.3, false);

    // Airport aircraft (1100, 700)
    this.spawnVehicleInstance(this.findVehicleDef("veh_helicopter"), 1065, 685, 0, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_light_jet"), 1110, 700, Math.PI / 2, false);

    // Military Base armor (600, 1200)
    this.spawnVehicleInstance(this.findVehicleDef("veh_tank"), 580, 1185, 0, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_rocket_truck"), 615, 1185, 0, false);

    // Moving Downtown Traffic
    const trafficTypes = ["veh_sedan", "veh_taxi", "veh_cargo_van", "veh_pickup_truck", "veh_city_bus"];
    const lanes = [-160, -80, 0, 80, 160];
    for (let i = 0; i < 10; i++) {
      const def = this.findVehicleDef(trafficTypes[i % trafficTypes.length]);
      const lane = lanes[i % lanes.length];
      const z = -180 + i * 38;
      this.spawnVehicleInstance(def, lane + 4.2, z, 0, true);
    }
  }

  spawnNPC(role, x, z) {
    const glbKey =
      role === "police"
        ? "police"
        : role === "gang"
        ? "gang"
        : role === "military"
        ? "military"
        : "citizen";
    const gltf = this.gltfCache.get(this.data.characters?.[glbKey]);
    const group = new THREE.Group();
    group.position.set(x, 0, z);

    let mixer = null;
    const actions = {};
    if (gltf) {
      const clone = SkeletonUtils.clone(gltf.scene);
      clone.traverse((n) => {
        if (n.isMesh) n.castShadow = true;
      });
      group.add(clone);
      mixer = new THREE.AnimationMixer(clone);
      for (const clip of gltf.animations || []) {
        actions[clip.name] = mixer.clipAction(clip);
      }
      if (actions.Walk_Cycle) actions.Walk_Cycle.play();
    } else {
      const m = new THREE.Mesh(
        new THREE.CapsuleGeometry(0.35, 1.0, 4, 8),
        new THREE.MeshStandardMaterial({
          color: role === "police" ? 0x1d4ed8 : role === "gang" ? 0xdc2626 : 0x10b981,
        })
      );
      m.position.y = 0.85;
      group.add(m);
    }

    this.scene.add(group);
    const npc = {
      role,
      mesh: group,
      mixer,
      actions,
      currentAnim: "Walk_Cycle",
      x,
      z,
      rotY: Math.random() * Math.PI * 2,
      hp: role === "military" ? 160 : role === "police" ? 110 : 75,
      alive: true,
      shootTimer: 1.2 + Math.random(),
      wanderTimer: 2 + Math.random() * 4,
      despawnTimer: 0,
    };
    this.npcs.push(npc);
    return npc;
  }

  setNpcAnim(npc, clipName, once = false) {
    if (!npc.mixer || npc.currentAnim === clipName) return;
    const next = npc.actions[clipName];
    if (!next) return;
    const prev = npc.actions[npc.currentAnim];
    if (prev) prev.fadeOut(0.15);
    next.reset();
    next.setLoop(once ? THREE.LoopOnce : THREE.LoopRepeat, once ? 1 : Infinity);
    next.clampWhenFinished = once;
    next.fadeIn(0.15).play();
    npc.currentAnim = clipName;
  }

  spawnInitialNPCs() {
    for (let i = 0; i < 18; i++) {
      const angle = (i / 18) * Math.PI * 2;
      const dist = 22 + (i % 5) * 28;
      this.spawnNPC("citizen", Math.cos(angle) * dist, Math.sin(angle) * dist);
    }
    // Gang rivals in Slums & Downtown alleys
    this.spawnNPC("gang", -46, -24);
    this.spawnNPC("gang", -52, -28);
    this.spawnNPC("gang", 55, -35);
    // Patrol officer near Police HQ
    this.spawnNPC("police", 72, -52);
  }

  startMission(index) {
    this.missionIdx = ((index % this.data.missions.length) + this.data.missions.length) % this.data.missions.length;
    const m = this.data.missions[this.missionIdx];
    this.missionStage = 0;
    this.missionTimer = m.timeLimitSeconds || 300;

    document.getElementById("mission-title").textContent =
      `NHIỆM VỤ ${String(this.missionIdx + 1).padStart(2, "0")}: ${m.title}`;
    const obj0 = (m.objectives && m.objectives[0]) || "Hoàn thành mục tiêu nhiệm vụ";
    document.getElementById("mission-objective").textContent =
      this.missionIdx === 0
        ? "Mục tiêu: Lại gần một chiếc xe và nhấn [E] để chiếm xe!"
        : `Mục tiêu: ${obj0} (Đi tới cột sáng vàng)`;
    const line0 = (m.dialogueLines && m.dialogueLines[0]) || "";
    document.getElementById("mission-dialogue").textContent = line0 ? `"${line0}"` : "";

    // Position golden mission beacon
    if (this.world.missionBeacon) {
      if (this.missionIdx === 0) {
        const sedan = this.vehicles[0];
        this.world.missionBeacon.position.set(sedan ? sedan.x : 14, 22.5, sedan ? sedan.z : 6);
      } else {
        const targetDist = this.data.districts[this.missionIdx % this.data.districts.length];
        const tx = (targetDist.centre?.x ?? 0) * 0.25 + ((this.missionIdx * 37) % 90) - 45;
        const tz = (targetDist.centre?.y ?? 0) * 0.25 + ((this.missionIdx * 53) % 90) - 45;
        this.world.missionBeacon.position.set(tx, 22.5, tz);
      }
    }
  }

  completeCurrentMission() {
    const m = this.data.missions[this.missionIdx];
    const cashReward = m.rewardsMoney || 750;
    const repReward = m.rewardsReputation || 15;
    this.player.cash += cashReward;
    this.player.rep += repReward;
    this.missionsCompleted++;
    this.sfx.playCash();

    const lastLine =
      m.dialogueLines && m.dialogueLines.length > 0
        ? m.dialogueLines[m.dialogueLines.length - 1]
        : "Tốt lắm!";
    document.getElementById("mission-dialogue").textContent = `"${lastLine}"`;
    this.showToast(`HOÀN THÀNH "${m.title}"! +$${cashReward} | +${repReward} REP`);
    this.updateStatsHUD();

    setTimeout(() => {
      this.startMission(this.missionIdx + 1);
    }, 3200);
  }

  showToast(msg) {
    const el = document.getElementById("toast-banner");
    el.textContent = msg;
    el.classList.add("visible");
    clearTimeout(this._toastTimeout);
    this._toastTimeout = setTimeout(() => el.classList.remove("visible"), 2800);
  }

  startGame() {
    this.started = true;
    this.sfx.ensure();
    document.activeElement?.blur?.();
    document.getElementById("main-menu").classList.add("hidden");
    document.getElementById("hud").classList.remove("hidden");
  }

  bindEvents() {
    document.getElementById("btn-play-now").addEventListener("click", () => this.startGame());
    document.getElementById("btn-menu-missions").addEventListener("click", () => {
      this.startGame();
      this.openModal("missions");
    });
    document.getElementById("btn-menu-arsenal").addEventListener("click", () => {
      this.startGame();
      this.openModal("weapons");
    });

    // HUD Quick Buttons
    document.getElementById("btn-hud-shop").addEventListener("click", () => this.openModal("weapons"));
    document.getElementById("btn-hud-map").addEventListener("click", () => this.openModal("districts"));
    document.getElementById("minimap-open-btn").addEventListener("click", () => this.openModal("districts"));
    document.getElementById("btn-hud-missions").addEventListener("click", () => this.openModal("missions"));
    document.getElementById("btn-hud-uav").addEventListener("click", () => this.toggleUAV());
    document.getElementById("btn-hud-cam").addEventListener("click", () => this.toggleCameraMode());
    document.getElementById("btn-hud-touch").addEventListener("click", () => {
      document.getElementById("touch-controls").classList.toggle("visible");
    });
    document.getElementById("weapon-cycle-card").addEventListener("click", () => this.cycleQuickWeapon(1));

    // Modal controls
    document.getElementById("btn-close-modal").addEventListener("click", () => this.closeModals());
    document.getElementById("btn-close-interior").addEventListener("click", () => this.closeModals());
    document.getElementById("tab-weapons").addEventListener("click", () => this.openModal("weapons"));
    document.getElementById("tab-vehicles").addEventListener("click", () => this.openModal("vehicles"));
    document.getElementById("tab-districts").addEventListener("click", () => this.openModal("districts"));
    document.getElementById("tab-missions").addEventListener("click", () => this.openModal("missions"));

    // Keyboard controls
    window.addEventListener("keydown", (e) => {
      const code = e.code;
      this.keys[code] = true;

      if (!this.started && code === "Enter") {
        this.startGame();
        return;
      }
      if (code === "Escape") {
        if (this.uavMode) this.toggleUAV();
        this.closeModals();
        return;
      }
      if (code === "Tab") {
        e.preventDefault();
        if (this.pausedModal) this.closeModals();
        else this.openModal("weapons");
        return;
      }
      if (!this.started || this.pausedModal) return;

      if (code === "KeyE") this.handleContextInteract();
      if (code === "KeyF") this.handleEnterInteriorOrMelee();
      if (code === "KeyR") this.startReload();
      if (code === "KeyV") this.toggleCameraMode();
      if (code === "KeyU") this.toggleUAV();
      if (code === "KeyM") this.openModal("districts");
      if (code === "KeyJ") this.openModal("missions");
      if (code === "KeyB") {
        this.player.emoteTimer = 2.0;
        this.playPlayerAnim("Emote_Dance");
      }
      if (code === "KeyH" && this.player.inVehicle) {
        this.sfx.playHorn();
      }
      if (code === "KeyK") {
        this.fireWeapon();
      }
      if (code.startsWith("Digit")) {
        const slot = parseInt(code.replace("Digit", ""), 10) - 1;
        if (slot >= 0 && slot < this.quickSlots.length) {
          this.equipWeaponByIndex(this.quickSlots[slot]);
        }
      }
    });

    window.addEventListener("keyup", (e) => {
      this.keys[e.code] = false;
    });

    // Pointer / Mouse Look & Shooting
    const canvas = this.renderer.domElement;
    canvas.addEventListener("mousedown", (e) => {
      if (!this.started || this.pausedModal) return;
      if (e.button === 0) {
        this.mouseDown = true;
        if (this.uavMode) {
          this.fireUavStrike();
        } else {
          this.fireWeapon();
        }
      }
      if (document.pointerLockElement !== canvas && !("ontouchstart" in window)) {
        canvas.requestPointerLock?.();
      }
    });

    window.addEventListener("mouseup", () => {
      this.mouseDown = false;
    });

    window.addEventListener("mousemove", (e) => {
      if (!this.started || this.pausedModal) return;
      if (document.pointerLockElement === canvas || e.buttons === 2) {
        this.yaw -= e.movementX * 0.0026;
        this.pitch = Math.max(-0.55, Math.min(0.68, this.pitch + e.movementY * 0.0022));
      }
    });

    window.addEventListener("wheel", (e) => {
      if (!this.started || this.pausedModal) return;
      this.cycleQuickWeapon(e.deltaY > 0 ? 1 : -1);
    });

    this.bindTouchControls();
  }

  bindTouchControls() {
    if ("ontouchstart" in window) {
      document.getElementById("touch-controls").classList.add("visible");
    }
    const zone = document.getElementById("touch-joystick-zone");
    const knob = document.getElementById("touch-joystick-knob");
    let activeTouch = false;

    const updateStick = (clientX, clientY) => {
      const rect = zone.getBoundingClientRect();
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      let dx = clientX - cx;
      let dy = clientY - cy;
      const maxR = 42;
      const d = Math.hypot(dx, dy);
      if (d > maxR) {
        dx = (dx / d) * maxR;
        dy = (dy / d) * maxR;
      }
      knob.style.transform = `translate(${dx}px, ${dy}px)`;
      this.touchVec.x = dx / maxR;
      this.touchVec.y = dy / maxR;
    };

    zone.addEventListener("pointerdown", (e) => {
      activeTouch = true;
      updateStick(e.clientX, e.clientY);
    });
    window.addEventListener("pointermove", (e) => {
      if (activeTouch) updateStick(e.clientX, e.clientY);
    });
    window.addEventListener("pointerup", () => {
      activeTouch = false;
      knob.style.transform = "translate(0px, 0px)";
      this.touchVec.x = 0;
      this.touchVec.y = 0;
    });

    document.getElementById("btn-touch-fire").addEventListener("click", () => this.fireWeapon());
    document.getElementById("btn-touch-use").addEventListener("click", () => this.handleContextInteract());
    document.getElementById("btn-touch-reload").addEventListener("click", () => this.startReload());
    document.getElementById("btn-touch-jump").addEventListener("click", () => {
      if (this.player.onGround && !this.player.inVehicle) {
        this.player.vy = 7.8;
        this.player.onGround = false;
      }
    });
  }

  cycleQuickWeapon(dir) {
    const curPos = this.quickSlots.indexOf(this.equippedIdx);
    const nextPos = ((curPos + dir) % this.quickSlots.length + this.quickSlots.length) % this.quickSlots.length;
    this.equipWeaponByIndex(this.quickSlots[nextPos]);
  }

  equipWeaponByIndex(idx) {
    if (idx < 0 || idx >= this.weapons.length) return;
    this.equippedIdx = idx;
    this.reloading = false;
    this.ammoInMag = this.currentWeapon().magazineSize || 12;
    this.attachWeaponModel();
    this.updateWeaponHUD();
  }

  updateWeaponHUD() {
    const w = this.currentWeapon();
    document.getElementById("weapon-name").textContent = w.displayName || w.weaponId;
    document.getElementById("weapon-ammo").textContent = this.reloading
      ? "ĐANG NẠP..."
      : `${this.ammoInMag} / ∞`;
    const iconEl = document.getElementById("weapon-icon");
    if (w.iconUrl) iconEl.src = w.iconUrl;
  }

  updateStatsHUD() {
    document.getElementById("hud-cash").textContent = `$${Math.floor(this.player.cash).toLocaleString()}`;
    document.getElementById("hud-rep").textContent = `${this.player.rep} REP`;
    document.getElementById("hp-fill").style.width = `${Math.max(0, (this.player.hp / this.player.maxHp) * 100)}%`;
    document.getElementById("hp-text").textContent = `${Math.max(0, Math.round(this.player.hp))}`;
    document.getElementById("armor-fill").style.width = `${Math.max(0, (this.player.armor / this.player.maxArmor) * 100)}%`;
    document.getElementById("armor-text").textContent = `${Math.max(0, Math.round(this.player.armor))}`;

    const starsWrap = document.getElementById("wanted-stars");
    const stars = starsWrap.querySelectorAll(".star");
    stars.forEach((s, i) => s.classList.toggle("active", i < this.player.wanted));
    starsWrap.classList.toggle("siren", this.player.wanted > 0);
  }

  addWanted(amount) {
    const prev = this.player.wanted;
    this.player.wanted = Math.max(0, Math.min(5, this.player.wanted + amount));
    this.player.wantedDecayTimer = 28;
    this.updateStatsHUD();
    if (this.player.wanted > prev) {
      this.spawnWantedEnforcement();
    }
  }

  spawnWantedEnforcement() {
    const px = this.player.inVehicle ? this.player.inVehicle.x : this.player.x;
    const pz = this.player.inVehicle ? this.player.inVehicle.z : this.player.z;
    const w = this.player.wanted;
    const activePolice = this.npcs.filter((n) => n.alive && (n.role === "police" || n.role === "military")).length;
    if (activePolice >= 8) return;

    const count = w >= 4 ? 3 : 2;
    for (let i = 0; i < count; i++) {
      const ang = Math.random() * Math.PI * 2;
      const sx = px + Math.cos(ang) * 34;
      const sz = pz + Math.sin(ang) * 34;
      this.spawnNPC(w >= 4 ? "military" : "police", sx, sz);
    }
    if (w >= 2) {
      const ang = Math.random() * Math.PI * 2;
      const def = this.findVehicleDef(w >= 5 ? "veh_tank" : "veh_police_cruiser");
      this.spawnVehicleInstance(def, px + Math.cos(ang) * 42, pz + Math.sin(ang) * 42, ang + Math.PI, false);
    }
  }

  toggleCameraMode() {
    this.firstPersonMode = !this.firstPersonMode;
    this.refreshCockpitOverlay();
    this.showToast(
      this.firstPersonMode ? "GÓC NHÌN THỨ NHẤT / BUỒNG LÁI (1P)" : "GÓC NHÌN THỨ BA (3P)"
    );
  }

  refreshCockpitOverlay() {
    const overlay = document.getElementById("cockpit-overlay");
    const img = document.getElementById("cockpit-img");
    if (this.firstPersonMode && this.player.inVehicle && this.player.inVehicle.def.cockpitUrl) {
      img.src = this.player.inVehicle.def.cockpitUrl;
      overlay.classList.add("visible");
    } else {
      overlay.classList.remove("visible");
    }
  }

  toggleUAV() {
    this.uavMode = !this.uavMode;
    document.getElementById("uav-overlay").classList.toggle("visible", this.uavMode);
    document.getElementById("btn-hud-uav").classList.toggle("active", this.uavMode);
    if (this.uavMode) {
      this.showToast("UAV TRINH SÁT ĐÃ KÍCH HOẠT — NHẤP CHUỘT TRÁI ĐỂ KHÔNG KÍCH!");
    }
  }

  fireUavStrike() {
    const px = this.player.inVehicle ? this.player.inVehicle.x : this.player.x;
    const pz = this.player.inVehicle ? this.player.inVehicle.z : this.player.z;
    const tx = px - Math.sin(this.yaw) * 18;
    const tz = pz - Math.cos(this.yaw) * 18;
    this.triggerExplosion(tx, 0.5, tz, 14, 240);
    this.showToast("TÊN LỬA UAV TRÚNG MỤC TIÊU!");
  }

  startReload() {
    const w = this.currentWeapon();
    const maxMag = w.magazineSize || 12;
    if (this.reloading || this.ammoInMag >= maxMag) return;
    this.reloading = true;
    this.reloadTimer = w.reloadTime || 1.5;
    this.playPlayerAnim("Reload_Weapon", true);
    this.updateWeaponHUD();
  }

  fireWeapon() {
    if (this.fireCooldown > 0 || this.reloading) return;

    // Tank main gun if driving a tank!
    if (this.player.inVehicle && this.player.inVehicle.isTank) {
      const v = this.player.inVehicle;
      this.fireCooldown = 1.1;
      const dx = Math.sin(v.rotY);
      const dz = Math.cos(v.rotY);
      this.spawnRocketProjectile(v.x + dx * 3.2, 1.6, v.z + dz * 3.2, dx, -0.02, dz, 55, 280);
      this.sfx.playExplosion();
      return;
    }

    const w = this.currentWeapon();
    const maxMag = w.magazineSize || 12;
    if (maxMag > 0 && this.ammoInMag <= 0) {
      this.startReload();
      return;
    }

    this.fireCooldown = Math.max(0.07, w.fireRate || 0.2);
    if (maxMag > 0) this.ammoInMag--;
    this.updateWeaponHUD();
    this.sfx.playGunshot(w.weaponClass || 0);

    if (!this.player.inVehicle) {
      this.player.mesh.rotation.y = this.yaw + Math.PI;
      this.playPlayerAnim(w.weaponClass === 6 ? "Melee_Swing" : "Shoot_Recoil", true);
    }

    // Ray origin & direction from camera center
    const origin = new THREE.Vector3();
    const dir = new THREE.Vector3();
    this.camera.getWorldPosition(origin);
    this.camera.getWorldDirection(dir);

    // Muzzle flash light pulse
    this.spawnMuzzleSpark(
      this.player.x - Math.sin(this.yaw) * 0.8,
      1.38,
      this.player.z - Math.cos(this.yaw) * 0.8
    );

    // Projectile launcher weapons (Rocket / Grenade)
    if (w.projectileSpeed > 0 || w.weaponClass === 5) {
      this.spawnRocketProjectile(
        this.player.x - Math.sin(this.yaw) * 1.2,
        1.45,
        this.player.z - Math.cos(this.yaw) * 1.2,
        dir.x,
        dir.y,
        dir.z,
        w.projectileSpeed || 48,
        w.damage || 200
      );
      return;
    }

    // Hitscan pellets
    const pellets = Math.max(1, w.pellets || 1);
    const range = w.range || 75;
    let hitSomething = false;

    for (let p = 0; p < pellets; p++) {
      const spreadRad = ((w.spread || 1.0) * Math.PI) / 180;
      const pDir = dir.clone();
      pDir.x += (Math.random() - 0.5) * spreadRad;
      pDir.y += (Math.random() - 0.5) * spreadRad;
      pDir.z += (Math.random() - 0.5) * spreadRad;
      pDir.normalize();

      // Check Explosive Barrels
      for (const b of this.world.explosiveBarrels) {
        if (!b.alive) continue;
        if (this.rayHitsSphere(origin, pDir, b.x, 0.7, b.z, 1.05, range)) {
          b.alive = false;
          this.scene.remove(b.mesh);
          this.triggerExplosion(b.x, 0.6, b.z, 10, 190);
          hitSomething = true;
          break;
        }
      }

      // Check NPCs
      for (const npc of this.npcs) {
        if (!npc.alive) continue;
        if (this.rayHitsSphere(origin, pDir, npc.x, 1.0, npc.z, 0.85, range)) {
          this.damageNPC(npc, w.damage || 24);
          hitSomething = true;
          break;
        }
      }

      // Check Vehicles
      for (const veh of this.vehicles) {
        if (!veh.alive || veh === this.player.inVehicle) continue;
        if (this.rayHitsSphere(origin, pDir, veh.x, 1.0, veh.z, 2.2, range)) {
          this.damageVehicle(veh, w.damage || 24);
          hitSomething = true;
          break;
        }
      }
    }

    if (hitSomething) {
      const ch = document.getElementById("crosshair");
      ch.classList.add("hit");
      setTimeout(() => ch.classList.remove("hit"), 110);
    }
  }

  rayHitsSphere(origin, dir, sx, sy, sz, radius, maxDist) {
    const ocX = sx - origin.x;
    const ocY = sy - origin.y;
    const ocZ = sz - origin.z;
    const proj = ocX * dir.x + ocY * dir.y + ocZ * dir.z;
    if (proj < 0 || proj > maxDist) return false;
    const distSq = ocX * ocX + ocY * ocY + ocZ * ocZ - proj * proj;
    return distSq <= radius * radius;
  }

  spawnRocketProjectile(x, y, z, dx, dy, dz, speed, dmg) {
    const mesh = new THREE.Mesh(
      new THREE.SphereGeometry(0.22, 8, 8),
      new THREE.MeshBasicMaterial({ color: 0xffbe0b })
    );
    mesh.position.set(x, y, z);
    this.scene.add(mesh);
    this.projectiles.push({ mesh, x, y, z, dx, dy, dz, speed, dmg, life: 3.2 });
  }

  spawnMuzzleSpark(x, y, z) {
    const spark = new THREE.Mesh(
      new THREE.SphereGeometry(0.18, 6, 6),
      new THREE.MeshBasicMaterial({ color: 0xfde047 })
    );
    spark.position.set(x, y, z);
    this.scene.add(spark);
    this.vfxParticles.push({ mesh: spark, vy: 0.4, scaleRate: 4, life: 0.09 });
  }

  triggerExplosion(x, y, z, radius = 9, maxDamage = 180) {
    this.sfx.playExplosion();
    this.addWanted(1);

    // Fireball + Shockwave VFX
    const fireball = new THREE.Mesh(
      new THREE.SphereGeometry(1.4, 14, 14),
      new THREE.MeshBasicMaterial({ color: 0xf97316, transparent: true, opacity: 0.92 })
    );
    fireball.position.set(x, y + 0.8, z);
    this.scene.add(fireball);
    this.vfxParticles.push({ mesh: fireball, vy: 2.2, scaleRate: 7.5, life: 0.55 });

    const ring = new THREE.Mesh(
      new THREE.RingGeometry(0.5, 1.4, 24),
      new THREE.MeshBasicMaterial({
        color: 0xfef08a,
        side: THREE.DoubleSide,
        transparent: true,
        opacity: 0.85,
      })
    );
    ring.rotation.x = -Math.PI / 2;
    ring.position.set(x, 0.15, z);
    this.scene.add(ring);
    this.vfxParticles.push({ mesh: ring, vy: 0, scaleRate: 16, life: 0.42 });

    // Damage nearby NPCs, Vehicles & Chain-Reaction Barrels
    for (const npc of this.npcs) {
      if (!npc.alive) continue;
      const d = Math.hypot(npc.x - x, npc.z - z);
      if (d < radius) {
        this.damageNPC(npc, maxDamage * (1 - d / radius));
      }
    }
    for (const veh of this.vehicles) {
      if (!veh.alive) continue;
      const d = Math.hypot(veh.x - x, veh.z - z);
      if (d < radius) {
        this.damageVehicle(veh, maxDamage * 2.5 * (1 - d / radius));
      }
    }
    for (const b of this.world.explosiveBarrels) {
      if (!b.alive) continue;
      if (Math.hypot(b.x - x, b.z - z) < radius * 0.85) {
        b.alive = false;
        this.scene.remove(b.mesh);
        setTimeout(() => this.triggerExplosion(b.x, 0.6, b.z, 9, 170), 120);
      }
    }
  }

  damageNPC(npc, amount) {
    npc.hp -= amount;
    if (npc.hp <= 0 && npc.alive) {
      npc.alive = false;
      npc.despawnTimer = 6.0;
      this.setNpcAnim(npc, "Death_Collapse", true);
      if (!npc.mixer) {
        npc.mesh.rotation.x = -Math.PI / 2;
        npc.mesh.position.y = 0.25;
      }
      const drop = npc.role === "gang" ? 120 : npc.role === "military" ? 180 : 45;
      this.player.cash += drop;
      this.player.rep += 2;
      this.addWanted(npc.role === "police" || npc.role === "military" ? 2 : 1);
      this.updateStatsHUD();
    } else {
      this.setNpcAnim(npc, "Hit_Stagger", true);
    }
  }

  damageVehicle(veh, amount) {
    veh.hp -= amount;
    if (veh.hp <= 0 && veh.alive) {
      veh.alive = false;
      if (this.player.inVehicle === veh) {
        this.exitVehicle();
      }
      this.triggerExplosion(veh.x, 1.0, veh.z, 10, 180);
      veh.mesh.traverse((n) => {
        if (n.isMesh && n.material) {
          n.material = new THREE.MeshStandardMaterial({ color: 0x1f2937, roughness: 0.95 });
        }
      });
    }
  }

  damagePlayer(amount) {
    if (this.player.armor > 0) {
      const absorb = Math.min(this.player.armor, amount * 0.65);
      this.player.armor -= absorb;
      amount -= absorb;
    }
    this.player.hp -= amount;
    const flash = document.getElementById("damage-flash");
    flash.classList.add("active");
    setTimeout(() => flash.classList.remove("active"), 180);

    if (this.player.hp <= 0) {
      // Respawn at Downtown Hospital with full HP
      if (this.player.inVehicle) this.exitVehicle();
      this.player.hp = this.player.maxHp;
      this.player.armor = 50;
      this.player.wanted = 0;
      this.player.cash = Math.max(0, this.player.cash - 100);
      this.player.x = 0;
      this.player.z = 10;
      this.player.mesh.position.set(0, 0, 10);
      this.showToast("ĐÃ HỒI SINH TẠI BỆNH VIỆN TRUNG TÂM (-$100)");
    }
    this.updateStatsHUD();
  }

  handleContextInteract() {
    if (this.player.inVehicle) {
      this.exitVehicle();
      return;
    }

    // Check nearby ATM first
    for (const atm of this.world.atms) {
      if (atm.cooldown <= 0 && Math.hypot(atm.x - this.player.x, atm.z - this.player.z) < 3.6) {
        atm.cooldown = 30;
        this.player.cash += 350;
        this.sfx.playCash();
        this.addWanted(1);
        this.showToast("ĐÃ HACK CÂY ATM! +$350 (+1★ TRUY NÃ)");
        return;
      }
    }

    // Check nearby Vehicle to Enter/Hijack
    let nearest = null;
    let bestDist = 5.2;
    for (const v of this.vehicles) {
      if (!v.alive) continue;
      const d = Math.hypot(v.x - this.player.x, v.z - this.player.z);
      if (d < bestDist) {
        bestDist = d;
        nearest = v;
      }
    }
    if (nearest) {
      this.enterVehicle(nearest);
    }
  }

  enterVehicle(veh) {
    veh.aiTraffic = false;
    this.player.inVehicle = veh;
    this.player.mesh.visible = false;
    this.yaw = veh.rotY + Math.PI;
    const dist = veh.isFlying ? 11.5 : 7.8;
    const height = veh.isFlying ? 4.4 : 3.1;
    this.camera.position.set(
      veh.x - Math.sin(veh.rotY) * dist,
      veh.y + height,
      veh.z - Math.cos(veh.rotY) * dist
    );
    if (veh.def.cockpitUrl) {
      document.getElementById("cockpit-img").src = veh.def.cockpitUrl;
    }
    document.getElementById("vehicle-hud").classList.add("visible");
    document.getElementById("veh-name").textContent = veh.def.vehicleName || veh.def.vehicleId;
    this.refreshCockpitOverlay();
    this.showToast(`ĐÃ LÊN XE: ${veh.def.vehicleName}`);

    // Complete Mission 01 ("Wake Up, Dude" -> "Steal a car")!
    if (this.missionIdx === 0) {
      this.completeCurrentMission();
    }
  }

  exitVehicle() {
    const v = this.player.inVehicle;
    if (!v) return;
    this.player.inVehicle = null;
    this.player.x = v.x + Math.cos(v.rotY) * 2.4;
    this.player.y = Math.max(0, v.y);
    this.player.z = v.z - Math.sin(v.rotY) * 2.4;
    this.player.mesh.position.set(this.player.x, this.player.y, this.player.z);
    this.player.mesh.visible = true;
    document.getElementById("vehicle-hud").classList.remove("visible");
    this.refreshCockpitOverlay();
  }

  handleEnterInteriorOrMelee() {
    if (this.player.inVehicle) return;
    for (const m of this.world.interiorMarkers) {
      if (Math.hypot(m.info.pos.x - this.player.x, m.info.pos.z - this.player.z) < 4.5) {
        this.openInteriorModal(m.info);
        return;
      }
    }
    // Otherwise perform quick melee strike
    this.playPlayerAnim("Melee_Swing", true);
    for (const npc of this.npcs) {
      if (npc.alive && Math.hypot(npc.x - this.player.x, npc.z - this.player.z) < 2.6) {
        this.damageNPC(npc, 55);
      }
    }
  }

  openInteriorModal(info) {
    this.pausedModal = true;
    document.exitPointerLock?.();
    const modal = document.getElementById("interior-modal");
    document.getElementById("interior-title").textContent = info.name;
    document.getElementById("interior-img").src = info.imageUrl || "";
    document.getElementById("interior-desc").textContent = info.action;
    const btn = document.getElementById("btn-interior-action");
    btn.onclick = () => {
      if (info.rewardCash) {
        this.player.cash += info.rewardCash;
        this.sfx.playCash();
      }
      if (info.healHp) {
        this.player.hp = Math.min(this.player.maxHp, this.player.hp + info.healHp);
        this.player.armor = this.player.maxArmor;
      }
      if (info.refillAmmo) {
        this.ammoInMag = this.currentWeapon().magazineSize || 30;
        this.updateWeaponHUD();
      }
      if (info.clearWanted) {
        this.player.wanted = 0;
      } else if (info.wantedGain) {
        this.addWanted(info.wantedGain);
      }
      this.updateStatsHUD();
      this.closeModals();
      this.showToast(`ĐÃ THỰC HIỆN TẠI ${info.name.toUpperCase()}!`);
    };
    modal.classList.add("visible");
  }

  openModal(tab) {
    this.pausedModal = true;
    document.exitPointerLock?.();
    const modal = document.getElementById("catalog-modal");
    modal.classList.add("visible");

    ["weapons", "vehicles", "districts", "missions"].forEach((t) => {
      document.getElementById(`tab-${t}`).classList.toggle("active", t === tab);
    });

    const grid = document.getElementById("modal-grid");
    grid.innerHTML = "";

    if (tab === "weapons") {
      this.weapons.forEach((w, idx) => {
        const card = document.createElement("div");
        card.className = "catalog-item";
        card.innerHTML = `
          <div>
            <h3>${w.displayName}</h3>
            <div class="catalog-stats">
              Sát thương: <strong>${w.damage}</strong>${w.pellets > 1 ? ` × ${w.pellets}` : ""} |
              Băng đạn: <strong>${w.magazineSize}</strong><br/>
              Tầm bắn: ${w.range}m | Tốc bắn: ${(1 / Math.max(0.05, w.fireRate)).toFixed(1)} phát/s
            </div>
          </div>
          <button type="button" data-wpn-idx="${idx}">
            ${idx === this.equippedIdx ? "✓ ĐANG TRANG BỊ" : "TRANG BỊ NGAY"}
          </button>
        `;
        card.querySelector("button").addEventListener("click", () => {
          this.equipWeaponByIndex(idx);
          if (!this.quickSlots.includes(idx)) this.quickSlots.push(idx);
          this.closeModals();
          this.showToast(`ĐÃ TRANG BỊ: ${w.displayName}`);
        });
        grid.appendChild(card);
      });
    } else if (tab === "vehicles") {
      this.data.vehicles.forEach((v) => {
        const card = document.createElement("div");
        card.className = "catalog-item";
        card.innerHTML = `
          <div>
            <h3>${v.vehicleName}</h3>
            <div class="catalog-stats">
              Tốc độ tối đa: <strong>${Math.round((v.maxSpeed || 28) * 3.6)} km/h</strong><br/>
              Độ bền: <strong>${v.maxHealth} HP</strong> | Chỗ ngồi: ${v.seats}
            </div>
          </div>
          <button type="button">GỌI XE TỚI VỊ TRÍ</button>
        `;
        card.querySelector("button").addEventListener("click", () => {
          this.spawnVehicleNextToPlayer(v.vehicleId);
          this.closeModals();
        });
        grid.appendChild(card);
      });
    } else if (tab === "districts") {
      this.data.districts.forEach((d) => {
        const cx = d.centre?.x ?? 0;
        const cz = d.centre?.y ?? 0;
        const card = document.createElement("div");
        card.className = "catalog-item";
        card.innerHTML = `
          <div>
            <h3>${d.labelVi}</h3>
            <div class="catalog-stats">
              Tọa độ: (${cx}m, ${cz}m)<br/>
              Quy mô: ${d.size?.x ?? 300}m × ${d.size?.y ?? 300}m
            </div>
          </div>
          <button type="button">DỊCH CHUYỂN NHANH</button>
        `;
        card.querySelector("button").addEventListener("click", () => {
          this.teleportPlayer(cx, cz + 12);
          this.closeModals();
          this.showToast(`ĐÃ TỚI: ${d.labelVi}`);
        });
        grid.appendChild(card);
      });
    } else if (tab === "missions") {
      this.data.missions.forEach((m, idx) => {
        const card = document.createElement("div");
        card.className = "catalog-item";
        card.innerHTML = `
          <div>
            <h3>#${String(idx + 1).padStart(2, "0")} — ${m.title}</h3>
            <div class="catalog-stats">
              Thưởng: <strong>$${m.rewardsMoney}</strong> &amp; <strong>+${m.rewardsReputation} REP</strong><br/>
              ${(m.objectives && m.objectives[0]) || ""}
            </div>
          </div>
          <button type="button">NHẬN NHIỆM VỤ</button>
        `;
        card.querySelector("button").addEventListener("click", () => {
          this.startMission(idx);
          this.closeModals();
          this.showToast(`BẮT ĐẦU NHIỆM VỤ: ${m.title}`);
        });
        grid.appendChild(card);
      });
    }
  }

  spawnVehicleNextToPlayer(vehicleId) {
    const def = this.findVehicleDef(vehicleId);
    const px = this.player.inVehicle ? this.player.inVehicle.x : this.player.x;
    const pz = this.player.inVehicle ? this.player.inVehicle.z : this.player.z;
    const sx = px - Math.sin(this.yaw) * 5.2;
    const sz = pz - Math.cos(this.yaw) * 5.2;
    const veh = this.spawnVehicleInstance(def, sx, sz, this.yaw + Math.PI, false);
    this.showToast(`ĐÃ GỌI PHƯƠNG TIỆN: ${def.vehicleName}!`);
    return veh;
  }

  teleportPlayer(x, z) {
    if (this.player.inVehicle) this.exitVehicle();
    const safe = this.world.resolveCircleAABB(x, z, 1.5);
    this.player.x = safe.x;
    this.player.y = 0;
    this.player.z = safe.z;
    this.player.mesh.position.set(safe.x, 0, safe.z);
  }

  closeModals() {
    this.pausedModal = false;
    document.activeElement?.blur?.();
    document.getElementById("catalog-modal").classList.remove("visible");
    document.getElementById("interior-modal").classList.remove("visible");
  }

  updatePlayerAndVehicle(dt) {
    if (this.fireCooldown > 0) this.fireCooldown -= dt;

    if (this.reloading) {
      this.reloadTimer -= dt;
      if (this.reloadTimer <= 0) {
        this.reloading = false;
        this.ammoInMag = this.currentWeapon().magazineSize || 12;
        this.updateWeaponHUD();
      }
    }

    if (this.mouseDown && (this.currentWeapon().isAutomatic || this.currentWeapon().fireRate <= 0.14)) {
      this.fireWeapon();
    }

    // Arrow-key camera turn support (great for laptop trackpads & tests)
    if (this.keys["ArrowLeft"]) this.yaw += 2.1 * dt;
    if (this.keys["ArrowRight"]) this.yaw -= 2.1 * dt;

    if (this.player.inVehicle) {
      this.updateDrivenVehicle(dt);
    } else {
      this.updateOnFootPlayer(dt);
    }

    // Update current district badge
    const px = this.player.inVehicle ? this.player.inVehicle.x : this.player.x;
    const pz = this.player.inVehicle ? this.player.inVehicle.z : this.player.z;
    let activeDistrict = "Trung Tâm Thành Phố (Downtown)";
    for (const d of this.data.districts) {
      const cx = d.centre?.x ?? 0;
      const cz = d.centre?.y ?? 0;
      const hx = (d.size?.x ?? 300) / 2;
      const hz = (d.size?.y ?? 300) / 2;
      if (Math.abs(px - cx) <= hx && Math.abs(pz - cz) <= hz) {
        activeDistrict = d.labelVi;
        break;
      }
    }
    document.getElementById("hud-district").textContent = activeDistrict;

    // Check Mission Waypoint arrival for Missions 02..20
    if (this.missionIdx > 0 && this.world.missionBeacon) {
      const bx = this.world.missionBeacon.position.x;
      const bz = this.world.missionBeacon.position.z;
      if (Math.hypot(px - bx, pz - bz) < 7.5) {
        this.completeCurrentMission();
      }
    }

    // Contextual interaction prompt
    this.updateInteractionPrompt(px, pz);
  }

  updateOnFootPlayer(dt) {
    let forward = (this.keys["KeyW"] ? 1 : 0) - (this.keys["KeyS"] ? 1 : 0) - this.touchVec.y;
    let strafe = (this.keys["KeyD"] ? 1 : 0) - (this.keys["KeyA"] ? 1 : 0) + this.touchVec.x;

    const len = Math.hypot(forward, strafe);
    const sprinting = this.keys["ShiftLeft"] || this.keys["ShiftRight"];
    const speed = sprinting ? 10.5 : 6.2;

    if (len > 0.05) {
      forward /= Math.max(1, len);
      strafe /= Math.max(1, len);
      const sin = Math.sin(this.yaw);
      const cos = Math.cos(this.yaw);
      const moveX = (-sin * forward + cos * strafe) * speed * dt;
      const moveZ = (-cos * forward - sin * strafe) * speed * dt;

      const resolved = this.world.resolveCircleAABB(
        this.player.x + moveX,
        this.player.z + moveZ,
        0.55
      );
      this.player.x = resolved.x;
      this.player.z = resolved.z;
      this.player.mesh.rotation.y = Math.atan2(moveX, moveZ);
      this.player.emoteTimer = 0;
      if (this.player.onGround) {
        this.playPlayerAnim(sprinting ? "Sprint_Cycle" : "Run_Cycle");
      }
    } else if (this.player.onGround && this.player.emoteTimer <= 0 && !this.reloading && this.fireCooldown <= 0) {
      this.playPlayerAnim("Idle_Breathe");
    }

    if (this.player.emoteTimer > 0) this.player.emoteTimer -= dt;

    // Jump & Gravity
    if (this.keys["Space"] && this.player.onGround) {
      this.player.vy = 7.8;
      this.player.onGround = false;
      this.playPlayerAnim("Jump_Takeoff", true);
    }
    if (!this.player.onGround) {
      this.player.vy -= 20 * dt;
      this.player.y += this.player.vy * dt;
      if (this.player.y <= 0) {
        this.player.y = 0;
        this.player.vy = 0;
        this.player.onGround = true;
      }
    }

    this.player.mesh.position.set(this.player.x, this.player.y, this.player.z);
    if (this.player.mixer) this.player.mixer.update(dt);
  }

  updateDrivenVehicle(dt) {
    const v = this.player.inVehicle;
    const maxSpeed = v.def.maxSpeed || 32;
    const accel = (v.def.acceleration || 12) * 1.85;
    const throttle = (this.keys["KeyW"] ? 1 : 0) - (this.keys["KeyS"] ? 1 : 0) - this.touchVec.y;
    const steer = (this.keys["KeyA"] ? 1 : 0) - (this.keys["KeyD"] ? 1 : 0) - this.touchVec.x;

    if (throttle > 0) {
      v.speed = Math.min(maxSpeed, v.speed + accel * throttle * dt);
    } else if (throttle < 0) {
      v.speed = Math.max(-maxSpeed * 0.42, v.speed + accel * 1.4 * throttle * dt);
    } else {
      v.speed *= Math.max(0, 1 - 1.8 * dt);
    }

    if (this.keys["Space"] && !v.isFlying) {
      v.speed *= Math.max(0, 1 - 5.5 * dt);
    }

    // Helicopter / Jet vertical flight
    if (v.isFlying) {
      if (this.keys["Space"]) v.y = Math.min(85, v.y + 14 * dt);
      if (this.keys["KeyC"] || this.keys["ControlLeft"]) v.y = Math.max(0, v.y - 14 * dt);
      v.rotY += steer * 1.65 * dt;
    } else if (Math.abs(v.speed) > 0.4) {
      const dirSign = v.speed >= 0 ? 1 : -1;
      v.rotY += steer * 1.95 * dirSign * dt;
    }

    const nx = v.x + Math.sin(v.rotY) * v.speed * dt;
    const nz = v.z + Math.cos(v.rotY) * v.speed * dt;

    if (v.y > 12) {
      v.x = nx;
      v.z = nz;
    } else {
      const res = this.world.resolveCircleAABB(nx, nz, 1.65);
      if (res.hit && Math.abs(v.speed) > 8) {
        v.speed *= -0.25;
      }
      v.x = res.x;
      v.z = res.z;
    }

    v.mesh.position.set(v.x, v.y, v.z);
    v.mesh.rotation.y = v.rotY;

    // Spin wheels & rotors
    for (const w of v.wheels) {
      w.rotation.x += v.speed * dt * 1.6;
    }
    if (v.rotorMesh) {
      v.rotorMesh.rotation.y += 22 * dt;
    }

    // Roadkill / impact check at high speed
    if (Math.abs(v.speed) > 7 && v.y < 2) {
      for (const npc of this.npcs) {
        if (npc.alive && Math.hypot(npc.x - v.x, npc.z - v.z) < 2.1) {
          this.damageNPC(npc, 120);
        }
      }
    }

    this.player.x = v.x;
    this.player.y = v.y;
    this.player.z = v.z;

    document.getElementById("veh-speed").textContent = `${Math.round(Math.abs(v.speed) * 3.6)}`;
    document.getElementById("veh-hp").textContent =
      `Độ bền: ${Math.max(0, Math.round((v.hp / v.maxHp) * 100))}%`;
  }

  updateInteractionPrompt(px, pz) {
    const promptEl = document.getElementById("interaction-prompt");
    if (this.player.inVehicle) {
      promptEl.textContent = this.player.inVehicle.isFlying
        ? "[Space/C] Bay lên/Hạ cánh | [V] Buồng lái | [E] Xuống máy bay"
        : "[E] Xuống xe | [V] Đổi góc nhìn Buồng lái | [Space] Phanh tay";
      promptEl.classList.add("visible");
      return;
    }

    for (const m of this.world.interiorMarkers) {
      if (Math.hypot(m.info.pos.x - px, m.info.pos.z - pz) < 4.5) {
        promptEl.textContent = `[F] Vào ${m.info.name}`;
        promptEl.classList.add("visible");
        return;
      }
    }
    for (const atm of this.world.atms) {
      if (atm.cooldown <= 0 && Math.hypot(atm.x - px, atm.z - pz) < 3.6) {
        promptEl.textContent = "[E] Hack cây ATM (+$350)";
        promptEl.classList.add("visible");
        return;
      }
    }
    for (const v of this.vehicles) {
      if (v.alive && Math.hypot(v.x - px, v.z - pz) < 5.0) {
        promptEl.textContent = `[E] Lên xe ${v.def.vehicleName}`;
        promptEl.classList.add("visible");
        return;
      }
    }
    promptEl.classList.remove("visible");
  }

  updateWorldEntities(dt) {
    const px = this.player.x;
    const pz = this.player.z;

    // Wanted decay
    if (this.player.wanted > 0) {
      this.player.wantedDecayTimer -= dt;
      if (this.player.wantedDecayTimer <= 0) {
        this.player.wanted = Math.max(0, this.player.wanted - 1);
        this.player.wantedDecayTimer = 25;
        this.updateStatsHUD();
      }
    }

    // Mission timer
    if (this.started && !this.pausedModal) {
      this.missionTimer = Math.max(0, this.missionTimer - dt);
      const mins = Math.floor(this.missionTimer / 60);
      const secs = Math.floor(this.missionTimer % 60);
      document.getElementById("mission-timer").textContent =
        `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
    }

    // ATM cooldowns
    for (const atm of this.world.atms) {
      if (atm.cooldown > 0) atm.cooldown -= dt;
    }

    // AI Traffic Vehicles
    for (const v of this.vehicles) {
      if (v.sirenLight && this.player.wanted > 0) {
        v.sirenLight.material.color.setHex(
          Math.floor(performance.now() / 220) % 2 === 0 ? 0xef4444 : 0x3b82f6
        );
      }
      if (!v.alive || !v.aiTraffic || v === this.player.inVehicle) continue;
      v.z += 9.5 * dt;
      if (v.z > 240) v.z = -240;
      v.mesh.position.set(v.x, 0, v.z);
    }

    // NPCs AI
    for (let i = this.npcs.length - 1; i >= 0; i--) {
      const npc = this.npcs[i];
      if (npc.mixer) npc.mixer.update(dt);
      if (!npc.alive) {
        npc.despawnTimer -= dt;
        if (npc.despawnTimer <= 0) {
          this.scene.remove(npc.mesh);
          this.npcs.splice(i, 1);
        }
        continue;
      }

      const dx = px - npc.x;
      const dz = pz - npc.z;
      const dist = Math.hypot(dx, dz);

      const hostile =
        npc.role === "gang" ||
        ((npc.role === "police" || npc.role === "military") && this.player.wanted > 0);

      if (hostile && dist < 48) {
        npc.rotY = Math.atan2(dx, dz);
        if (dist > 9) {
          const step = 4.6 * dt;
          const res = this.world.resolveCircleAABB(
            npc.x + (dx / dist) * step,
            npc.z + (dz / dist) * step,
            0.45
          );
          npc.x = res.x;
          npc.z = res.z;
          this.setNpcAnim(npc, "Run_Cycle");
        } else {
          this.setNpcAnim(npc, "Aim_OneHand_Pistol");
        }
        npc.shootTimer -= dt;
        if (npc.shootTimer <= 0 && dist < 28) {
          npc.shootTimer = npc.role === "military" ? 0.85 : 1.45;
          if (Math.random() < 0.45) {
            this.damagePlayer(npc.role === "military" ? 8 : 5);
          }
        }
      } else {
        npc.wanderTimer -= dt;
        if (npc.wanderTimer <= 0) {
          npc.wanderTimer = 3 + Math.random() * 4;
          npc.rotY += (Math.random() - 0.5) * 1.8;
        }
        const res = this.world.resolveCircleAABB(
          npc.x + Math.sin(npc.rotY) * 1.65 * dt,
          npc.z + Math.cos(npc.rotY) * 1.65 * dt,
          0.45
        );
        if (res.hit) npc.rotY += Math.PI * 0.75;
        npc.x = res.x;
        npc.z = res.z;
        this.setNpcAnim(npc, "Walk_Cycle");
      }

      npc.mesh.position.set(npc.x, 0, npc.z);
      npc.mesh.rotation.y = npc.rotY;
    }

    // Rocket / Shell Projectiles
    for (let i = this.projectiles.length - 1; i >= 0; i--) {
      const p = this.projectiles[i];
      p.life -= dt;
      p.x += p.dx * p.speed * dt;
      p.y += p.dy * p.speed * dt;
      p.z += p.dz * p.speed * dt;
      p.mesh.position.set(p.x, p.y, p.z);

      const hitGround = p.y <= 0.2;
      const hitBldg = this.world.resolveCircleAABB(p.x, p.z, 0.3).hit;
      if (hitGround || hitBldg || p.life <= 0) {
        this.scene.remove(p.mesh);
        this.projectiles.splice(i, 1);
        this.triggerExplosion(p.x, Math.max(0.2, p.y), p.z, 11, p.dmg);
      }
    }

    // VFX Particles
    for (let i = this.vfxParticles.length - 1; i >= 0; i--) {
      const fx = this.vfxParticles[i];
      fx.life -= dt;
      fx.mesh.position.y += fx.vy * dt;
      fx.mesh.scale.addScalar(fx.scaleRate * dt);
      if (fx.mesh.material.opacity !== undefined) {
        fx.mesh.material.opacity = Math.max(0, fx.life * 1.8);
      }
      if (fx.life <= 0) {
        this.scene.remove(fx.mesh);
        this.vfxParticles.splice(i, 1);
      }
    }
  }

  updateCamera(t) {
    if (!this.started) {
      // Cinematic Main Menu orbit over Downtown
      const r = 48;
      this.camera.position.set(Math.cos(t * 0.18) * r, 24, Math.sin(t * 0.18) * r);
      this.camera.lookAt(0, 4, 0);
      return;
    }

    const px = this.player.x;
    const py = this.player.y;
    const pz = this.player.z;

    if (this.uavMode) {
      this.camera.position.set(px, py + 58, pz + 8);
      this.camera.lookAt(px - Math.sin(this.yaw) * 18, py, pz - Math.cos(this.yaw) * 18);
      return;
    }

    if (this.player.inVehicle) {
      const v = this.player.inVehicle;
      if (this.firstPersonMode) {
        this.camera.position.set(
          v.x + Math.sin(v.rotY) * 0.35,
          v.y + 1.45,
          v.z + Math.cos(v.rotY) * 0.35
        );
        this.camera.lookAt(
          v.x + Math.sin(v.rotY) * 30,
          v.y + 1.25,
          v.z + Math.cos(v.rotY) * 30
        );
      } else {
        const dist = v.isFlying ? 11.5 : 7.8;
        const height = v.isFlying ? 4.4 : 3.1;
        const cx = v.x - Math.sin(v.rotY) * dist;
        const cz = v.z - Math.cos(v.rotY) * dist;
        this.camera.position.lerp(new THREE.Vector3(cx, v.y + height, cz), 0.18);
        this.camera.lookAt(v.x + Math.sin(v.rotY) * 6, v.y + 1.2, v.z + Math.cos(v.rotY) * 6);
      }
      return;
    }

    if (this.firstPersonMode) {
      this.camera.position.set(px, py + 1.62, pz);
      this.camera.lookAt(
        px - Math.sin(this.yaw) * 20,
        py + 1.62 - Math.sin(this.pitch) * 16,
        pz - Math.cos(this.yaw) * 20
      );
    } else {
      // Over-the-right-shoulder 3rd person action cam
      const dist = 4.6;
      const shoulderOffset = 0.65;
      const sin = Math.sin(this.yaw);
      const cos = Math.cos(this.yaw);
      const camX = px + sin * dist + cos * shoulderOffset;
      const camZ = pz + cos * dist - sin * shoulderOffset;
      const camY = Math.max(0.8, py + 2.05 + Math.sin(this.pitch) * 2.6);
      this.camera.position.set(camX, camY, camZ);
      this.camera.lookAt(
        px - sin * 14,
        py + 1.45 - Math.sin(this.pitch) * 8,
        pz - cos * 14
      );
    }

    // Keep shadow frustum centered on player
    if (this.world?.sunLight) {
      this.world.sunLight.position.set(px + 110, 210, pz + 90);
      this.world.sunLight.target.position.set(px, 0, pz);
      this.world.sunLight.target.updateMatrixWorld();
    }
  }

  renderMinimap() {
    const canvas = document.getElementById("minimap-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    const scale = 0.55; // meters to pixels
    const px = this.player.x;
    const pz = this.player.z;

    ctx.fillStyle = "#0f172a";
    ctx.fillRect(0, 0, w, h);

    ctx.save();
    ctx.translate(w / 2, h / 2);

    // Roads
    ctx.strokeStyle = "#334155";
    ctx.lineWidth = 5;
    for (const c of [-240, -160, -80, 0, 80, 160, 240]) {
      const rx = (c - px) * scale;
      const rz = (c - pz) * scale;
      ctx.beginPath();
      ctx.moveTo(rx, -200);
      ctx.lineTo(rx, 200);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(-200, rz);
      ctx.lineTo(200, rz);
      ctx.stroke();
    }

    // Vehicles
    for (const v of this.vehicles) {
      if (!v.alive) continue;
      const vx = (v.x - px) * scale;
      const vz = (v.z - pz) * scale;
      if (Math.abs(vx) < 84 && Math.abs(vz) < 84) {
        ctx.fillStyle = "#38bdf8";
        ctx.fillRect(vx - 2.5, vz - 2.5, 5, 5);
      }
    }

    // NPCs
    for (const n of this.npcs) {
      if (!n.alive) continue;
      const nx = (n.x - px) * scale;
      const nz = (n.z - pz) * scale;
      if (Math.abs(nx) < 84 && Math.abs(nz) < 84) {
        ctx.fillStyle =
          n.role === "police" || n.role === "military"
            ? "#ef4444"
            : n.role === "gang"
            ? "#f97316"
            : "#94a3b8";
        ctx.beginPath();
        ctx.arc(nx, nz, 2.2, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // Mission Waypoint Beacon
    if (this.world.missionBeacon) {
      const bx = Math.max(-76, Math.min(76, (this.world.missionBeacon.position.x - px) * scale));
      const bz = Math.max(-76, Math.min(76, (this.world.missionBeacon.position.z - pz) * scale));
      ctx.fillStyle = "#f5b027";
      ctx.beginPath();
      ctx.arc(bx, bz, 4.8, 0, Math.PI * 2);
      ctx.fill();
    }

    // Player Arrow
    ctx.rotate(this.player.inVehicle ? -this.player.inVehicle.rotY + Math.PI : -this.yaw);
    ctx.fillStyle = "#2ec4b6";
    ctx.beginPath();
    ctx.moveTo(0, -7);
    ctx.lineTo(5, 6);
    ctx.lineTo(-5, 6);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  getDiagnostics() {
    return {
      started: this.started,
      fps: Math.round(this.fps),
      loadedGlbCount: this.loadedGlbCount,
      dataCounts: this.data?.counts || {},
      player: {
        x: Number(this.player.x.toFixed(2)),
        y: Number(this.player.y.toFixed(2)),
        z: Number(this.player.z.toFixed(2)),
        hp: Math.round(this.player.hp),
        armor: Math.round(this.player.armor),
        cash: Math.round(this.player.cash),
        rep: this.player.rep,
        wanted: this.player.wanted,
        currentAnim: this.player.currentAnim,
        inVehicle: this.player.inVehicle ? this.player.inVehicle.def.vehicleId : null,
        vehicleSpeedKmh: this.player.inVehicle
          ? Math.round(Math.abs(this.player.inVehicle.speed) * 3.6)
          : 0,
      },
      weapon: {
        id: this.currentWeapon().weaponId,
        name: this.currentWeapon().displayName,
        ammoInMag: this.ammoInMag,
        reloading: this.reloading,
      },
      mission: {
        index: this.missionIdx,
        title: this.data?.missions[this.missionIdx]?.title,
        missionsCompleted: this.missionsCompleted,
      },
      world: {
        activeVehicles: this.vehicles.filter((v) => v.alive).length,
        activeNpcs: this.npcs.filter((n) => n.alive).length,
        intactBarrels: this.world.explosiveBarrels.filter((b) => b.alive).length,
        firstPersonMode: this.firstPersonMode,
        uavMode: this.uavMode,
      },
    };
  }

  stepSimulation(dt = 0.04, steps = 1) {
    for (let i = 0; i < steps; i++) {
      if (this.started && !this.pausedModal) {
        this.updatePlayerAndVehicle(dt);
      }
      this.updateWorldEntities(dt);
    }
    this.updateCamera(this.clock.elapsedTime);
    if (this.started) {
      this.renderMinimap();
    }
    this.renderer.render(this.scene, this.camera);
  }

  animate() {
    requestAnimationFrame(() => this.animate());
    const dt = Math.min(0.05, this.clock.getDelta());
    const elapsed = this.clock.elapsedTime;

    this._frameAccum += dt;
    this._frameCount++;
    if (this._frameAccum >= 0.5) {
      this.fps = this._frameCount / this._frameAccum;
      this._frameAccum = 0;
      this._frameCount = 0;
    }

    if (this.started && !this.pausedModal) {
      this.updatePlayerAndVehicle(dt);
    }
    this.updateWorldEntities(dt);
    this.updateCamera(elapsed);
    if (this.started) {
      this.renderMinimap();
    }
    this.renderer.render(this.scene, this.camera);
  }
}

const game = new DudeChaosGame();
window.__DUDE_GAME__ = game;
game.init().catch((err) => {
  console.error("DudeChaosGame init failed:", err);
});
