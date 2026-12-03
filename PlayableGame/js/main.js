import * as THREE from "three";
import { GLTFLoader } from "../vendor/addons/loaders/GLTFLoader.js";
import * as SkeletonUtils from "../vendor/addons/utils/SkeletonUtils.js";
import { SoundEngine } from "./audio.js";
import { OpenWorldBuilder } from "./world.js";

function lerpAngle(a, b, t) {
  let diff = ((b - a + Math.PI) % (Math.PI * 2)) - Math.PI;
  if (diff < -Math.PI) diff += Math.PI * 2;
  return a + diff * Math.min(1, t);
}

// Map Vietnamese Telex / VNI & lowercase characters to physical movement/action key codes
const KEY_CHAR_MAP = {
  w: "KeyW",
  ư: "KeyW",
  W: "KeyW",
  Ư: "KeyW",
  a: "KeyA",
  ă: "KeyA",
  â: "KeyA",
  s: "KeyS",
  d: "KeyD",
  đ: "KeyD",
  e: "KeyE",
  ê: "KeyE",
  f: "KeyF",
  r: "KeyR",
  v: "KeyV",
  u: "KeyU",
  m: "KeyM",
  j: "KeyJ",
  b: "KeyB",
  k: "KeyK",
  l: "KeyL",
  h: "KeyH",
  c: "KeyC",
  " ": "Space",
};

const GAMEPLAY_PREVENT_CODES = new Set([
  "KeyW",
  "KeyA",
  "KeyS",
  "KeyD",
  "ArrowUp",
  "ArrowDown",
  "ArrowLeft",
  "ArrowRight",
  "Space",
  "Tab",
]);

function getWeaponPalette(w) {
  const id = w?.weaponId || "";
  const cls = w?.weaponClass ?? 0;
  if (id.includes("ak") || id.includes("sawn") || id.includes("double")) {
    return { main: "#334155", accent: "#9a3412", glow: null }; // Blued steel + rich walnut wood
  }
  if (id.includes("laser") || id.includes("railgun") || id.includes("arc") || id.includes("charge")) {
    return { main: "#1e293b", accent: "#06b6d4", glow: "#22d3ee" }; // Sci-fi neon cyan plasma
  }
  if (id.includes("katana") || cls === 6) {
    return { main: "#e2e8f0", accent: "#dc2626", glow: null }; // Mirror steel blade + crimson hilt
  }
  if (cls === 3 || id.includes("shotgun")) {
    return { main: "#475569", accent: "#dc2626", glow: null }; // Chrome steel + red shotgun shells
  }
  if (cls === 5 || id.includes("rocket") || id.includes("grenade") || id.includes("mortar")) {
    return { main: "#3f6212", accent: "#facc15", glow: null }; // Military olive + hazard yellow warhead
  }
  if (cls === 4 || id.includes("sniper") || id.includes("dmr") || id.includes("anti_")) {
    return { main: "#365314", accent: "#1e293b", glow: null }; // Tactical sniper green + black scope
  }
  if (cls === 1 || id.includes("uzi") || id.includes("smg") || id.includes("pdw")) {
    return { main: "#ca8a04", accent: "#18181b", glow: null }; // Coyote tan + matte black
  }
  if (id.includes("revolver")) {
    return { main: "#cbd5e1", accent: "#7c2d12", glow: null }; // Chrome + walnut grip
  }
  return { main: "#334155", accent: "#f59e0b", glow: null }; // Gunmetal + brass/amber
}

class DudeChaosGame {
  constructor() {
    this.sfx = new SoundEngine();
    this.loader = new GLTFLoader();
    this.clock = new THREE.Clock();

    this.data = null;
    this.world = null;
    this.started = false;
    this.pausedModal = false;
    this.uavMode = false;
    this.firstPersonMode = false;

    // Input & Pointer Lock state
    this.keys = {};
    this.mouseDown = false;
    this.aimingADS = false;
    this.pointerLocked = false;
    this.pointerLockBlocked = false; // True if sandboxed iframe blocks native PointerLock
    this.lastMouseX = null;
    this.lastMouseY = null;
    this.mouseLookIdleTimer = 0;

    this.yaw = 0;
    this.pitch = 0.14;
    this.touchVec = { x: 0, y: 0 };

    // Player & progression state
    this.player = {
      x: 0,
      y: 0,
      z: 10,
      vx: 0,
      vy: 0,
      vz: 0,
      facingYaw: Math.PI,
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
      viewmodelGroup: null,
      viewmodelRecoil: 0,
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

    const starterIds = [
      "wpn_ak_rifle",
      "wpn_9mm_pistol",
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
    this.ammoInMag = this.currentWeapon().magazineSize || 30;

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
      `Sẵn sàng! Đã nạp ${this.data.counts.totalAssets} cấu hình Unity .asset & ${this.loadedGlbCount} mô hình 3D .GLB có màu.`;

    this.animate();
  }

  initRenderer() {
    const container = document.getElementById("game-canvas-container");
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(
      62,
      window.innerWidth / window.innerHeight,
      0.12,
      1400
    );
    this.scene.add(this.camera);

    // 3D Weapon Viewmodel anchored to camera (always visible in 1P & ADS!)
    this.player.viewmodelGroup = new THREE.Group();
    this.camera.add(this.player.viewmodelGroup);

    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer.setSize(window.innerWidth, window.innerHeight);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.BasicShadowMap;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.22;
    this.renderer.domElement.tabIndex = 0;
    container.appendChild(this.renderer.domElement);

    // Rich multi-angle lighting so colored PBR cars, weapons & characters pop vibrantly
    const ambientFill = new THREE.AmbientLight(0xffffff, 0.92);
    const rimFill = new THREE.DirectionalLight(0xdbeafe, 1.05);
    rimFill.position.set(-95, 115, -110);
    this.scene.add(ambientFill, rimFill);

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
            if (!n.isMesh) return;
            if (n.geometry && !n.geometry.attributes.normal) {
              n.geometry.computeVertexNormals();
            }
            const hasVCols = Boolean(n.geometry?.attributes?.color);
            if (n.material) {
              const mats = Array.isArray(n.material) ? n.material : [n.material];
              for (const mat of mats) {
                if (hasVCols) mat.vertexColors = true;
                if (mat.map) mat.map.colorSpace = THREE.SRGBColorSpace;
                if (typeof mat.metalness === "number") {
                  mat.metalness = Math.min(mat.metalness, 0.3);
                }
                if (typeof mat.roughness === "number") {
                  mat.roughness = Math.max(mat.roughness, 0.28);
                }
                mat.needsUpdate = true;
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
    for (const v of this.data.vehicles.slice(0, 6)) {
      urls.push(v.heroGlb || v.rigGlb);
    }
    await Promise.all(urls.filter(Boolean).map((u) => this.loadGLB(u)));
  }

  currentWeapon() {
    return (
      this.weapons[this.equippedIdx] || {
        weaponId: "wpn_ak_rifle",
        displayName: "AK Rifle",
        damage: 34,
        fireRate: 0.11,
        magazineSize: 30,
        reloadTime: 2.1,
        range: 95,
        pellets: 1,
        isAutomatic: 1,
        weaponClass: 2,
      }
    );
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
    group.rotation.y = this.player.facingYaw;
    this.scene.add(group);
    this.player.mesh = group;
    this.attachWeaponModel();
  }

  playPlayerAnim(name, loopOnce = false) {
    if (!this.player.mixer || this.player.currentAnim === name) return;
    const next = this.player.actions[name];
    if (!next) return;
    const prev = this.player.actions[this.player.currentAnim];
    if (prev) prev.fadeOut(0.14);
    next.reset();
    next.setLoop(loopOnce ? THREE.LoopOnce : THREE.LoopRepeat, loopOnce ? 1 : Infinity);
    next.clampWhenFinished = loopOnce;
    next.fadeIn(0.14).play();
    this.player.currentAnim = name;
  }

  styleWeaponMesh(mesh, weaponDef) {
    const pal = getWeaponPalette(weaponDef);
    let partIdx = 0;
    mesh.traverse((n) => {
      if (!n.isMesh) return;
      n.castShadow = true;
      const hasTex = Boolean(n.material?.map);
      const hasVCols = Boolean(n.geometry?.attributes?.color);
      if (!hasTex && !hasVCols) {
        const isAccent =
          (n.name && (n.name.includes("Magazine") || n.name.includes("Slide") || n.name.includes("Trigger"))) ||
          partIdx % 2 === 1;
        n.material = new THREE.MeshStandardMaterial({
          color: new THREE.Color(isAccent ? pal.accent : pal.main),
          emissive: pal.glow ? new THREE.Color(pal.glow) : new THREE.Color(0x000000),
          emissiveIntensity: pal.glow ? 0.45 : 0,
          roughness: isAccent ? 0.48 : 0.32,
          metalness: isAccent ? 0.22 : 0.55,
        });
      }
      partIdx++;
    });
  }

  buildProceduralColoredGun(weaponDef) {
    const pal = getWeaponPalette(weaponDef);
    const grp = new THREE.Group();
    const body = new THREE.Mesh(
      new THREE.BoxGeometry(0.1, 0.16, 0.58),
      new THREE.MeshStandardMaterial({ color: pal.main, metalness: 0.55, roughness: 0.3 })
    );
    const stockOrMag = new THREE.Mesh(
      new THREE.BoxGeometry(0.09, 0.22, 0.14),
      new THREE.MeshStandardMaterial({ color: pal.accent, roughness: 0.5 })
    );
    stockOrMag.position.set(0, -0.14, 0.05);
    const barrel = new THREE.Mesh(
      new THREE.CylinderGeometry(0.025, 0.025, 0.38, 8),
      new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.7, roughness: 0.25 })
    );
    barrel.rotation.x = Math.PI / 2;
    barrel.position.set(0, 0.04, 0.42);
    grp.add(body, stockOrMag, barrel);
    return grp;
  }

  async attachWeaponModel() {
    const w = this.currentWeapon();
    const url = w.heroGlb || w.rigGlb;
    const gltf = await this.loadGLB(url);

    // Detect if imported Hero GLB has barrel along X axis instead of Z axis
    let barrelAlongX = false;
    if (gltf) {
      const box = new THREE.Box3().setFromObject(gltf.scene);
      const sz = new THREE.Vector3();
      box.getSize(sz);
      barrelAlongX = sz.x > sz.z * 1.25;
    }

    // 1. Third-person right-hand weapon (barrel pointing forward along +Z of character)
    if (this.player.weaponSocket) {
      if (this.player.weaponMesh) {
        this.player.weaponSocket.remove(this.player.weaponMesh);
      }
      const mesh3p = gltf ? gltf.scene.clone(true) : this.buildProceduralColoredGun(w);
      this.styleWeaponMesh(mesh3p, w);
      mesh3p.scale.setScalar(1.25);
      mesh3p.rotation.y = barrelAlongX ? -Math.PI / 2 : 0;
      this.player.weaponSocket.add(mesh3p);
      this.player.weaponMesh = mesh3p;
    }

    // 2. First-person FPS camera viewmodel (barrel pointing forward along -Z toward crosshair)
    if (this.player.viewmodelGroup) {
      this.player.viewmodelGroup.clear();
      const vm = gltf ? gltf.scene.clone(true) : this.buildProceduralColoredGun(w);
      this.styleWeaponMesh(vm, w);
      vm.scale.setScalar(0.68);
      vm.rotation.y = barrelAlongX ? Math.PI / 2 : Math.PI;
      this.player.viewmodelGroup.add(vm);
      this.player.viewmodelGroup.position.set(0.28, -0.26, -0.52);
    }
  }

  applyVehicleLivery(model, vehDef) {
    const bodyColor = new THREE.Color(vehDef.colorHex || "#2563eb");
    const vid = vehDef.vehicleId || "";

    model.traverse((n) => {
      if (!n.isMesh) return;
      n.castShadow = true;
      n.receiveShadow = true;

      // Keep baked multi-zone vertex colors on AI3D_* Hero vehicles!
      if (n.geometry?.attributes?.color) {
        const mats = Array.isArray(n.material) ? n.material : [n.material];
        for (const m of mats) {
          m.vertexColors = true;
          m.metalness = 0.22;
          m.roughness = 0.3;
          m.needsUpdate = true;
        }
        return;
      }

      const nm = (n.name || "").toLowerCase();
      const matName = (n.material?.name || "").toLowerCase();

      if (nm.includes("wheel") || matName.includes("tire")) {
        n.material = new THREE.MeshStandardMaterial({
          color: 0x18181b,
          roughness: 0.82,
          metalness: 0.1,
        });
      } else if (nm.includes("glass") || matName.includes("glass")) {
        n.material = new THREE.MeshStandardMaterial({
          color: 0x1e3a5f,
          roughness: 0.12,
          metalness: 0.65,
        });
      } else if (nm.includes("door") && vid === "veh_police_cruiser") {
        // Classic white doors on black-and-white Police Cruiser!
        n.material = new THREE.MeshStandardMaterial({
          color: 0xf8fafc,
          roughness: 0.3,
          metalness: 0.25,
        });
      } else if (nm.includes("special") || matName.includes("metal")) {
        n.material = new THREE.MeshStandardMaterial({
          color: vid === "veh_ambulance" ? 0xdc2626 : 0x64748b,
          roughness: 0.35,
          metalness: 0.5,
        });
      } else {
        n.material = new THREE.MeshStandardMaterial({
          color: bodyColor,
          roughness: 0.28,
          metalness: 0.32,
        });
      }
    });
  }

  spawnVehicleInstance(vehDef, x, z, rotY = 0, aiTraffic = false) {
    const root = new THREE.Group();
    root.position.set(x, 0, z);
    root.rotation.y = rotY;

    const color = new THREE.Color(vehDef.colorHex || "#2563eb");
    const bodyGroup = new THREE.Group();
    root.add(bodyGroup);

    const isTank = vehDef.vehicleId === "veh_tank";
    const isHeli = vehDef.vehicleId === "veh_helicopter";
    const isJet = vehDef.vehicleId === "veh_light_jet";
    const isBike = vehDef.vehicleId.includes("bike");

    // Rich immediate multi-part placeholder while GLB streams
    const chassis = new THREE.Mesh(
      new THREE.BoxGeometry(isBike ? 0.85 : 2.05, isTank ? 1.35 : 0.95, isBike ? 2.2 : 4.45),
      new THREE.MeshStandardMaterial({ color, roughness: 0.28, metalness: 0.35 })
    );
    chassis.position.y = 0.68;
    chassis.castShadow = true;
    chassis.receiveShadow = true;
    bodyGroup.add(chassis);

    const cabin = new THREE.Mesh(
      new THREE.BoxGeometry(isBike ? 0.58 : 1.76, 0.68, isBike ? 0.8 : 2.15),
      new THREE.MeshStandardMaterial({ color: 0x1e3a5f, roughness: 0.14, metalness: 0.65 })
    );
    cabin.position.set(0, 1.35, -0.18);
    bodyGroup.add(cabin);

    // Glowing twin headlights & twin red brake lights on every ground vehicle
    if (!isHeli && !isJet && !isBike) {
      const hlMat = new THREE.MeshBasicMaterial({ color: 0xfef08a });
      const tlMat = new THREE.MeshBasicMaterial({ color: 0xef4444 });
      for (const side of [-0.68, 0.68]) {
        const hl = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.16, 0.08), hlMat);
        hl.position.set(side, 0.72, 2.26);
        const tl = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.16, 0.08), tlMat);
        tl.position.set(side, 0.76, -2.26);
        root.add(hl, tl);
      }
    }

    let rotorMesh = null;
    if (isHeli) {
      rotorMesh = new THREE.Mesh(
        new THREE.BoxGeometry(7.6, 0.08, 0.34),
        new THREE.MeshStandardMaterial({ color: 0xfacc15, roughness: 0.4 })
      );
      rotorMesh.position.set(0, 2.35, 0);
      root.add(rotorMesh);
    }

    let sirenLight = null;
    if (vehDef.vehicleId === "veh_police_cruiser" || vehDef.vehicleId === "veh_ambulance") {
      const bar = new THREE.Mesh(
        new THREE.BoxGeometry(1.15, 0.2, 0.32),
        new THREE.MeshBasicMaterial({ color: 0xef4444 })
      );
      bar.position.set(0, 1.92, -0.15);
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

    const glbUrl = vehDef.heroGlb || vehDef.rigGlb;
    this.loadGLB(glbUrl).then((gltf) => {
      if (!gltf || !vehObj.alive) return;
      bodyGroup.clear();
      const m = gltf.scene.clone(true);
      this.applyVehicleLivery(m, vehDef);
      m.traverse((n) => {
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
    return this.data.vehicles.find((v) => v.vehicleId === id) || this.data.vehicles[0];
  }

  spawnInitialVehicles() {
    // Colorful lineup parked right along Downtown Boulevard for instant driving!
    this.spawnVehicleInstance(this.findVehicleDef("veh_sedan"), 4.2, 16, 0.0, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_muscle_gt"), -4.2, 18, Math.PI, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_taxi"), 16, -8, Math.PI / 2, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_sport_coupe"), -14, 6, 0.4, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_sport_bike"), -5, 6, 0.2, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_police_cruiser"), 68, -56, 0, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_monster_truck"), -240, -340, 0.4, false);

    // Airport aircraft (1100, 700)
    this.spawnVehicleInstance(this.findVehicleDef("veh_helicopter"), 1065, 685, 0, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_light_jet"), 1110, 700, Math.PI / 2, false);

    // Military Base armor (600, 1200)
    this.spawnVehicleInstance(this.findVehicleDef("veh_tank"), 580, 1185, 0, false);
    this.spawnVehicleInstance(this.findVehicleDef("veh_rocket_truck"), 615, 1185, 0, false);

    // Moving Downtown Traffic in diverse colors
    const trafficTypes = [
      "veh_sedan",
      "veh_taxi",
      "veh_muscle_gt",
      "veh_sport_coupe",
      "veh_pickup_truck",
      "veh_city_bus",
      "veh_ambulance",
    ];
    const lanes = [-160, -80, 0, 80, 160];
    for (let i = 0; i < 12; i++) {
      const def = this.findVehicleDef(trafficTypes[i % trafficTypes.length]);
      const lane = lanes[i % lanes.length];
      const z = -190 + i * 34;
      this.spawnVehicleInstance(def, lane + 4.4, z, 0, true);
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
    this.spawnNPC("gang", -46, -24);
    this.spawnNPC("gang", -52, -28);
    this.spawnNPC("gang", 55, -35);
    this.spawnNPC("police", 72, -52);
  }

  startMission(index) {
    this.missionIdx = ((index % this.data.missions.length) + this.data.missions.length) % this.data.missions.length;
    const m = this.data.missions[this.missionIdx];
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

    if (this.world.missionBeacon) {
      if (this.missionIdx === 0) {
        const sedan = this.vehicles[0];
        this.world.missionBeacon.position.set(sedan ? sedan.x : 4.2, 22.5, sedan ? sedan.z : 16);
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

  focusViewport() {
    window.focus?.();
    this.renderer?.domElement?.focus?.({ preventScroll: true });
  }

  requestMouseLock() {
    this.focusViewport();
    const canvas = this.renderer?.domElement;
    if (!canvas || "ontouchstart" in window) return;
    if (document.pointerLockElement === canvas) {
      this.pointerLocked = true;
      this.updateMouseLockBadge();
      return;
    }
    try {
      const res = canvas.requestPointerLock?.();
      if (res && typeof res.catch === "function") {
        res.catch(() => {
          this.pointerLockBlocked = true;
          this.updateMouseLockBadge();
        });
      }
    } catch {
      this.pointerLockBlocked = true;
      this.updateMouseLockBadge();
    }
  }

  toggleMouseLock() {
    const canvas = this.renderer?.domElement;
    if (document.pointerLockElement === canvas) {
      document.exitPointerLock?.();
    } else {
      this.requestMouseLock();
    }
  }

  updateMouseLockBadge() {
    const badge = document.getElementById("mouse-lock-badge");
    if (!badge) return;
    if (!this.started || this.pausedModal) {
      badge.classList.add("hidden");
      return;
    }
    badge.classList.remove("hidden");
    if (this.pointerLocked) {
      badge.classList.add("locked");
      badge.textContent = "🔒 ĐÃ KHÓA CHUỘT 360° — [ESC] Mở chuột";
    } else if (this.pointerLockBlocked) {
      badge.classList.add("locked");
      badge.textContent = "🎯 XOAY CHUỘT TRỰC TIẾP ĐANG BẬT (Chế độ Khung nhúng)";
    } else {
      badge.classList.remove("locked");
      badge.textContent = "🔓 NHẤP MÀN HÌNH HOẶC NHẤN [L] ĐỂ KHÓA CHUỘT XOAY 360°";
    }
  }

  startGame(lockCursor = true) {
    this.started = true;
    this.sfx.ensure();
    document.activeElement?.blur?.();
    document.getElementById("main-menu").classList.add("hidden");
    document.getElementById("hud").classList.remove("hidden");
    this.focusViewport();
    if (lockCursor) {
      this.requestMouseLock();
    }
    this.updateMouseLockBadge();
  }

  resolveInputCode(e) {
    if (e.code && e.code !== "Unidentified" && e.code !== "") {
      return e.code;
    }
    if (e.key && KEY_CHAR_MAP[e.key]) {
      return KEY_CHAR_MAP[e.key];
    }
    return e.code || "";
  }

  bindEvents() {
    const canvas = this.renderer.domElement;

    // Pointer Lock lifecycle listeners
    document.addEventListener("pointerlockchange", () => {
      this.pointerLocked = document.pointerLockElement === canvas;
      this.lastMouseX = null;
      this.lastMouseY = null;
      this.updateMouseLockBadge();
    });
    document.addEventListener("pointerlockerror", () => {
      this.pointerLockBlocked = true;
      this.updateMouseLockBadge();
    });

    document.getElementById("mouse-lock-badge").addEventListener("click", () => {
      this.requestMouseLock();
    });

    // Clear stuck keys when tab/iframe loses focus
    window.addEventListener("blur", () => {
      this.keys = {};
      this.mouseDown = false;
      this.aimingADS = false;
    });
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        this.keys = {};
        this.mouseDown = false;
        this.aimingADS = false;
      }
    });

    document.getElementById("btn-play-now").addEventListener("click", () => this.startGame(true));
    document.getElementById("btn-menu-missions").addEventListener("click", () => {
      this.startGame(false);
      this.openModal("missions");
    });
    document.getElementById("btn-menu-arsenal").addEventListener("click", () => {
      this.startGame(false);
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

    // Keyboard controls (IME / Vietnamese Telex resilient!)
    window.addEventListener(
      "keydown",
      (e) => {
        const code = this.resolveInputCode(e);
        const mappedFromKey = e.key && KEY_CHAR_MAP[e.key];
        this.keys[code] = true;
        if (mappedFromKey) this.keys[mappedFromKey] = true;

        if (this.started && !this.pausedModal && GAMEPLAY_PREVENT_CODES.has(code)) {
          e.preventDefault();
        }

        if (!this.started && code === "Enter") {
          this.startGame(true);
          return;
        }
        if (code === "Escape") {
          if (this.uavMode) this.toggleUAV();
          if (this.pausedModal) this.closeModals();
          return;
        }
        if (code === "Tab") {
          e.preventDefault();
          if (this.pausedModal) this.closeModals();
          else this.openModal("weapons");
          return;
        }
        if (!this.started || this.pausedModal) return;

        if (e.repeat) return;
        if (code === "KeyL") this.toggleMouseLock();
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
      },
      { passive: false }
    );

    window.addEventListener("keyup", (e) => {
      const code = this.resolveInputCode(e);
      const mappedFromKey = e.key && KEY_CHAR_MAP[e.key];
      this.keys[code] = false;
      if (mappedFromKey) this.keys[mappedFromKey] = false;
    });

    // Disable right-click context menu on canvas so Right-Click works as Aim Zoom (ADS)
    canvas.addEventListener("contextmenu", (e) => e.preventDefault());

    canvas.addEventListener("mousedown", (e) => {
      this.focusViewport();
      if (!this.started || this.pausedModal) return;

      if (!this.pointerLocked && !this.pointerLockBlocked) {
        this.requestMouseLock();
      }

      if (e.button === 0) {
        this.mouseDown = true;
        if (this.uavMode) {
          this.fireUavStrike();
        } else {
          this.fireWeapon();
        }
      } else if (e.button === 2) {
        this.aimingADS = true;
      }
    });

    window.addEventListener("mouseup", (e) => {
      if (e.button === 0) this.mouseDown = false;
      if (e.button === 2) this.aimingADS = false;
    });

    window.addEventListener("mousemove", (e) => {
      if (!this.started || this.pausedModal) return;

      if (this.pointerLocked) {
        // Native 360° Pointer Lock delta
        const sens = this.aimingADS ? 0.0016 : 0.0026;
        this.yaw -= e.movementX * sens;
        this.pitch = Math.max(-0.62, Math.min(0.72, this.pitch + e.movementY * sens * 0.85));
        this.mouseLookIdleTimer = 1.8;
      } else if (this.pointerLockBlocked || e.buttons === 1 || e.buttons === 2) {
        // Fallback direct mouse-look when iframe sandbox blocks PointerLock or while dragging
        const dx =
          typeof e.movementX === "number" && e.movementX !== 0
            ? e.movementX
            : this.lastMouseX !== null
            ? e.clientX - this.lastMouseX
            : 0;
        const dy =
          typeof e.movementY === "number" && e.movementY !== 0
            ? e.movementY
            : this.lastMouseY !== null
            ? e.clientY - this.lastMouseY
            : 0;
        this.lastMouseX = e.clientX;
        this.lastMouseY = e.clientY;
        this.yaw -= dx * 0.0032;
        this.pitch = Math.max(-0.62, Math.min(0.72, this.pitch + dy * 0.0024));
        this.mouseLookIdleTimer = 1.8;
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
        this.player.vy = 8.2;
        this.player.onGround = false;
      }
    });
  }

  cycleQuickWeapon(dir) {
    const curPos = this.quickSlots.indexOf(this.equippedIdx);
    const nextPos =
      (((curPos + dir) % this.quickSlots.length) + this.quickSlots.length) % this.quickSlots.length;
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
    const activePolice = this.npcs.filter(
      (n) => n.alive && (n.role === "police" || n.role === "military")
    ).length;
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
    this.player.viewmodelRecoil = 0.14;
    this.updateWeaponHUD();
    this.sfx.playGunshot(w.weaponClass || 0);

    if (!this.player.inVehicle) {
      this.player.facingYaw = this.yaw + Math.PI;
      this.player.mesh.rotation.y = this.player.facingYaw;
      this.playPlayerAnim(w.weaponClass === 6 ? "Melee_Swing" : "Shoot_Recoil", true);
    }

    const origin = new THREE.Vector3();
    const dir = new THREE.Vector3();
    this.camera.getWorldPosition(origin);
    this.camera.getWorldDirection(dir);

    this.spawnMuzzleSpark(
      this.player.x - Math.sin(this.yaw) * 0.85,
      1.38,
      this.player.z - Math.cos(this.yaw) * 0.85
    );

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

    const pellets = Math.max(1, w.pellets || 1);
    const range = w.range || 75;
    let hitSomething = false;

    for (let p = 0; p < pellets; p++) {
      const spreadDeg = this.aimingADS ? (w.spread || 1.0) * 0.4 : w.spread || 1.0;
      const spreadRad = (spreadDeg * Math.PI) / 180;
      const pDir = dir.clone();
      pDir.x += (Math.random() - 0.5) * spreadRad;
      pDir.y += (Math.random() - 0.5) * spreadRad;
      pDir.z += (Math.random() - 0.5) * spreadRad;
      pDir.normalize();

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

      for (const npc of this.npcs) {
        if (!npc.alive) continue;
        if (this.rayHitsSphere(origin, pDir, npc.x, 1.0, npc.z, 0.85, range)) {
          this.damageNPC(npc, w.damage || 24);
          hitSomething = true;
          break;
        }
      }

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
      new THREE.SphereGeometry(0.24, 8, 8),
      new THREE.MeshBasicMaterial({ color: 0xffbe0b })
    );
    mesh.position.set(x, y, z);
    this.scene.add(mesh);
    this.projectiles.push({ mesh, x, y, z, dx, dy, dz, speed, dmg, life: 3.2 });
  }

  spawnMuzzleSpark(x, y, z) {
    const spark = new THREE.Mesh(
      new THREE.SphereGeometry(0.2, 6, 6),
      new THREE.MeshBasicMaterial({ color: 0xfde047 })
    );
    spark.position.set(x, y, z);
    this.scene.add(spark);
    this.vfxParticles.push({ mesh: spark, vy: 0.4, scaleRate: 4, life: 0.09 });
  }

  triggerExplosion(x, y, z, radius = 9, maxDamage = 180) {
    this.sfx.playExplosion();
    this.addWanted(1);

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
      if (this.player.inVehicle) this.exitVehicle();
      this.player.hp = this.player.maxHp;
      this.player.armor = 50;
      this.player.wanted = 0;
      this.player.cash = Math.max(0, this.player.cash - 100);
      this.player.x = 0;
      this.player.z = 10;
      this.player.vx = 0;
      this.player.vz = 0;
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

    let nearest = null;
    let bestDist = 5.4;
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
    this.player.vx = 0;
    this.player.vz = 0;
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
    this.playPlayerAnim("Melee_Swing", true);
    for (const npc of this.npcs) {
      if (npc.alive && Math.hypot(npc.x - this.player.x, npc.z - this.player.z) < 2.8) {
        this.damageNPC(npc, 55);
      }
    }
  }

  openInteriorModal(info) {
    this.pausedModal = true;
    document.exitPointerLock?.();
    this.updateMouseLockBadge();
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
    this.updateMouseLockBadge();
    const modal = document.getElementById("catalog-modal");
    modal.classList.add("visible");

    ["weapons", "vehicles", "districts", "missions"].forEach((t) => {
      document.getElementById(`tab-${t}`).classList.toggle("active", t === tab);
    });

    const grid = document.getElementById("modal-grid");
    grid.innerHTML = "";

    if (tab === "weapons") {
      this.weapons.forEach((w, idx) => {
        const pal = getWeaponPalette(w);
        const card = document.createElement("div");
        card.className = "catalog-item";
        card.style.borderTop = `3px solid ${pal.accent}`;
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
        card.style.borderTop = `3px solid ${v.colorHex || "#3b82f6"}`;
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
    this.player.vx = 0;
    this.player.vz = 0;
    this.player.mesh.position.set(safe.x, 0, safe.z);
  }

  closeModals() {
    this.pausedModal = false;
    document.activeElement?.blur?.();
    document.getElementById("catalog-modal").classList.remove("visible");
    document.getElementById("interior-modal").classList.remove("visible");
    this.focusViewport();
    this.updateMouseLockBadge();
  }

  readMoveAxes() {
    const fwd =
      (this.keys["KeyW"] || this.keys["ArrowUp"] ? 1 : 0) -
      (this.keys["KeyS"] || this.keys["ArrowDown"] ? 1 : 0) -
      this.touchVec.y;
    const str =
      (this.keys["KeyD"] || this.keys["ArrowRight"] ? 1 : 0) -
      (this.keys["KeyA"] || this.keys["ArrowLeft"] ? 1 : 0) +
      this.touchVec.x;
    return { fwd, str };
  }

  updatePlayerAndVehicle(dt) {
    if (this.fireCooldown > 0) this.fireCooldown -= dt;
    if (this.mouseLookIdleTimer > 0) this.mouseLookIdleTimer -= dt;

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

    // Smooth ADS FOV zoom on Right-Click
    const targetFov = this.aimingADS && !this.player.inVehicle ? 42 : 62;
    if (Math.abs(this.camera.fov - targetFov) > 0.2) {
      this.camera.fov += (targetFov - this.camera.fov) * Math.min(1, 14 * dt);
      this.camera.updateProjectionMatrix();
    }

    // Optional Q key quick camera recenter behind character/car
    if (this.keys["KeyQ"] && !this.player.inVehicle) {
      this.yaw = this.player.facingYaw - Math.PI;
    }

    if (this.player.inVehicle) {
      this.updateDrivenVehicle(dt);
    } else {
      this.updateOnFootPlayer(dt);
    }

    // Update 3D First-Person Weapon Viewmodel visibility & recoil animation
    if (this.player.viewmodelGroup) {
      const showVm =
        this.started &&
        !this.uavMode &&
        !this.player.inVehicle &&
        this.firstPersonMode;
      this.player.viewmodelGroup.visible = showVm;
      if (showVm) {
        this.player.viewmodelRecoil = Math.max(0, this.player.viewmodelRecoil - dt * 0.9);
        const reloadDip = this.reloading ? -0.18 : 0;
        const adsShiftX = this.aimingADS ? 0.14 : 0.28;
        this.player.viewmodelGroup.position.set(
          adsShiftX,
          -0.26 + reloadDip,
          -0.52 + this.player.viewmodelRecoil
        );
      }
    }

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

    if (this.missionIdx > 0 && this.world.missionBeacon) {
      const bx = this.world.missionBeacon.position.x;
      const bz = this.world.missionBeacon.position.z;
      if (Math.hypot(px - bx, pz - bz) < 7.5) {
        this.completeCurrentMission();
      }
    }

    this.updateInteractionPrompt(px, pz);
  }

  updateOnFootPlayer(dt) {
    let { fwd, str } = this.readMoveAxes();
    const inputLen = Math.hypot(fwd, str);
    const sprinting = this.keys["ShiftLeft"] || this.keys["ShiftRight"];
    const maxSpeed = sprinting ? 11.2 : 6.8;

    let targetVx = 0;
    let targetVz = 0;
    if (inputLen > 0.04) {
      fwd /= Math.max(1, inputLen);
      str /= Math.max(1, inputLen);
      const sin = Math.sin(this.yaw);
      const cos = Math.cos(this.yaw);
      targetVx = (-sin * fwd + cos * str) * maxSpeed;
      targetVz = (-cos * fwd - sin * str) * maxSpeed;
    }

    // Responsive smooth acceleration & crisp stop damping
    const accelRate = inputLen > 0.04 ? 18 : 14;
    this.player.vx += (targetVx - this.player.vx) * Math.min(1, accelRate * dt);
    this.player.vz += (targetVz - this.player.vz) * Math.min(1, accelRate * dt);

    const speedMag = Math.hypot(this.player.vx, this.player.vz);
    if (speedMag > 0.08) {
      const resolved = this.world.resolveCircleAABB(
        this.player.x + this.player.vx * dt,
        this.player.z + this.player.vz * dt,
        0.55
      );
      this.player.x = resolved.x;
      this.player.z = resolved.z;

      const desiredYaw =
        this.aimingADS || this.mouseDown
          ? this.yaw + Math.PI
          : Math.atan2(this.player.vx, this.player.vz);
      this.player.facingYaw = lerpAngle(this.player.facingYaw, desiredYaw, 16 * dt);
      this.player.mesh.rotation.y = this.player.facingYaw;
      this.player.emoteTimer = 0;

      if (this.player.onGround && !this.reloading && this.fireCooldown <= 0) {
        this.playPlayerAnim(sprinting && inputLen > 0.5 ? "Sprint_Cycle" : "Run_Cycle");
      }
    } else {
      this.player.vx = 0;
      this.player.vz = 0;
      if (this.aimingADS) {
        this.player.facingYaw = lerpAngle(this.player.facingYaw, this.yaw + Math.PI, 18 * dt);
        this.player.mesh.rotation.y = this.player.facingYaw;
      }
      if (
        this.player.onGround &&
        this.player.emoteTimer <= 0 &&
        !this.reloading &&
        this.fireCooldown <= 0
      ) {
        this.playPlayerAnim("Idle_Breathe");
      }
    }

    if (this.player.emoteTimer > 0) this.player.emoteTimer -= dt;

    // Jump & Gravity
    if (this.keys["Space"] && this.player.onGround) {
      this.player.vy = 8.2;
      this.player.onGround = false;
      this.playPlayerAnim("Jump_Takeoff", true);
    }
    if (!this.player.onGround) {
      this.player.vy -= 21 * dt;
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
    const accel = (v.def.acceleration || 12) * 1.95;
    const { fwd: throttle, str: steerRaw } = this.readMoveAxes();
    const steer = -steerRaw;

    if (throttle > 0) {
      v.speed = Math.min(maxSpeed, v.speed + accel * throttle * dt);
    } else if (throttle < 0) {
      v.speed = Math.max(-maxSpeed * 0.42, v.speed + accel * 1.45 * throttle * dt);
    } else {
      v.speed *= Math.max(0, 1 - 1.8 * dt);
    }

    if (this.keys["Space"] && !v.isFlying) {
      v.speed *= Math.max(0, 1 - 5.5 * dt);
    }

    if (v.isFlying) {
      if (this.keys["Space"]) v.y = Math.min(85, v.y + 14.5 * dt);
      if (this.keys["KeyC"] || this.keys["ControlLeft"]) v.y = Math.max(0, v.y - 14.5 * dt);
      v.rotY += steer * 1.75 * dt;
    } else if (Math.abs(v.speed) > 0.35) {
      const dirSign = v.speed >= 0 ? 1 : -1;
      v.rotY += steer * 2.05 * dirSign * dt;
    }

    // Smoothly auto-align chase camera yaw behind car when driving unless mouse was just moved
    if (this.mouseLookIdleTimer <= 0 && Math.abs(v.speed) > 1.2) {
      this.yaw = lerpAngle(this.yaw, v.rotY + Math.PI, 4.5 * dt);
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

    for (const w of v.wheels) {
      w.rotation.x += v.speed * dt * 1.6;
    }
    if (v.rotorMesh) {
      v.rotorMesh.rotation.y += 22 * dt;
    }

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
      if (v.alive && Math.hypot(v.x - px, v.z - pz) < 5.2) {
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

    if (this.player.wanted > 0) {
      this.player.wantedDecayTimer -= dt;
      if (this.player.wantedDecayTimer <= 0) {
        this.player.wanted = Math.max(0, this.player.wanted - 1);
        this.player.wantedDecayTimer = 25;
        this.updateStatsHUD();
      }
    }

    if (this.started && !this.pausedModal) {
      this.missionTimer = Math.max(0, this.missionTimer - dt);
      const mins = Math.floor(this.missionTimer / 60);
      const secs = Math.floor(this.missionTimer % 60);
      document.getElementById("mission-timer").textContent =
        `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
    }

    for (const atm of this.world.atms) {
      if (atm.cooldown > 0) atm.cooldown -= dt;
    }

    // Rotate & collect colorful ground Loot Pickups
    for (const item of this.world.lootPickups || []) {
      if (item.cooldown > 0) {
        item.cooldown -= dt;
        if (item.cooldown <= 0) {
          item.mesh.visible = true;
          item.ring.visible = true;
        }
        continue;
      }
      item.mesh.rotation.y += 2.2 * dt;
      item.mesh.position.y = 0.92 + Math.sin(this.clock.elapsedTime * 3 + item.x) * 0.14;

      if (this.started && Math.hypot(item.x - px, item.z - pz) < 2.2) {
        item.cooldown = 25;
        item.mesh.visible = false;
        item.ring.visible = false;
        this.sfx.playCash();

        if (item.kind === "weapon" && item.weaponId) {
          const wIdx = this.weapons.findIndex((w) => w.weaponId === item.weaponId);
          if (wIdx >= 0) {
            if (!this.quickSlots.includes(wIdx)) this.quickSlots.push(wIdx);
            this.equipWeaponByIndex(wIdx);
            this.showToast(`NHẶT VŨ KHÍ: ${this.weapons[wIdx].displayName}!`);
          }
        } else if (item.kind === "health") {
          this.player.hp = Math.min(this.player.maxHp, this.player.hp + 50);
          this.updateStatsHUD();
          this.showToast("NHẶT HỘP CỨU THƯƠNG (+50 MÁU)");
        } else if (item.kind === "armor") {
          this.player.armor = Math.min(this.player.maxArmor, this.player.armor + 50);
          this.updateStatsHUD();
          this.showToast("NHẶT ÁO GIÁP CHỐNG ĐẠN (+50 GIÁP)");
        } else if (item.kind === "cash") {
          this.player.cash += 300;
          this.updateStatsHUD();
          this.showToast("NHẶT CẶP TIỀN MẶT (+$300)");
        }
      }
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

    // Projectiles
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
      const r = 46;
      this.camera.position.set(Math.cos(t * 0.18) * r, 22, Math.sin(t * 0.18) * r);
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
        const dist = v.isFlying ? 11.5 : 7.6;
        const height = v.isFlying ? 4.4 : 3.05;
        const orbitYaw = this.mouseLookIdleTimer > 0 ? this.yaw + Math.PI : v.rotY;
        const cx = v.x - Math.sin(orbitYaw) * dist;
        const cz = v.z - Math.cos(orbitYaw) * dist;
        this.camera.position.lerp(new THREE.Vector3(cx, v.y + height, cz), 0.24);
        this.camera.lookAt(v.x + Math.sin(orbitYaw) * 6, v.y + 1.2, v.z + Math.cos(orbitYaw) * 6);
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
      const dist = this.aimingADS ? 3.1 : 4.5;
      const shoulderOffset = 0.68;
      const sin = Math.sin(this.yaw);
      const cos = Math.cos(this.yaw);
      const camX = px + sin * dist + cos * shoulderOffset;
      const camZ = pz + cos * dist - sin * shoulderOffset;
      const camY = Math.max(0.8, py + 2.02 + Math.sin(this.pitch) * 2.6);
      this.camera.position.set(camX, camY, camZ);
      this.camera.lookAt(
        px - sin * 14,
        py + 1.45 - Math.sin(this.pitch) * 8,
        pz - cos * 14
      );
    }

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
    const scale = 0.55;
    const px = this.player.x;
    const pz = this.player.z;

    ctx.fillStyle = "#0f172a";
    ctx.fillRect(0, 0, w, h);

    ctx.save();
    ctx.translate(w / 2, h / 2);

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

    for (const v of this.vehicles) {
      if (!v.alive) continue;
      const vx = (v.x - px) * scale;
      const vz = (v.z - pz) * scale;
      if (Math.abs(vx) < 84 && Math.abs(vz) < 84) {
        ctx.fillStyle = v.def.colorHex || "#38bdf8";
        ctx.fillRect(vx - 2.5, vz - 2.5, 5, 5);
      }
    }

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

    if (this.world.missionBeacon) {
      const bx = Math.max(-76, Math.min(76, (this.world.missionBeacon.position.x - px) * scale));
      const bz = Math.max(-76, Math.min(76, (this.world.missionBeacon.position.z - pz) * scale));
      ctx.fillStyle = "#f5b027";
      ctx.beginPath();
      ctx.arc(bx, bz, 4.8, 0, Math.PI * 2);
      ctx.fill();
    }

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
      pointerLocked: this.pointerLocked,
      pointerLockBlocked: this.pointerLockBlocked,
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
        lootPickups: (this.world.lootPickups || []).length,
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
