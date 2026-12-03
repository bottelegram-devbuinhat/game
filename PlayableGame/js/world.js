import * as THREE from "three";

export class OpenWorldBuilder {
  constructor(scene, gameData, gltfLoader) {
    this.scene = scene;
    this.data = gameData;
    this.loader = gltfLoader;
    this.buildingColliders = []; // { minX, maxX, minZ, maxZ, height }
    this.explosiveBarrels = [];  // { mesh, x, z, alive }
    this.atms = [];              // { mesh, x, z, cooldown }
    this.ammoCrates = [];        // { mesh, x, z, cooldown }
    this.lootPickups = [];       // { mesh, ring, x, z, kind, weaponId, cooldown }
    this.interiorMarkers = [];   // { info, mesh }
    this.missionBeacon = null;
    this.roadTexture = this.createAsphaltTexture();
    this.windowTexture = this.createBuildingWindowTexture();
  }

  createAsphaltTexture() {
    const c = document.createElement("canvas");
    c.width = 256;
    c.height = 256;
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#242830";
    ctx.fillRect(0, 0, 256, 256);
    // Subtle asphalt grain
    for (let i = 0; i < 1800; i++) {
      const v = 28 + Math.floor(Math.random() * 24);
      ctx.fillStyle = `rgb(${v},${v + 2},${v + 5})`;
      ctx.fillRect(Math.random() * 256, Math.random() * 256, 2, 2);
    }
    // Sidewalk curbs
    ctx.fillStyle = "#64748b";
    ctx.fillRect(0, 0, 22, 256);
    ctx.fillRect(234, 0, 22, 256);
    // Dashed yellow center line
    ctx.fillStyle = "#eab308";
    for (let y = 12; y < 256; y += 48) {
      ctx.fillRect(125, y, 6, 26);
    }
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(1, 50);
    return tex;
  }

  createBuildingWindowTexture() {
    const c = document.createElement("canvas");
    c.width = 128;
    c.height = 256;
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#2b3340";
    ctx.fillRect(0, 0, 128, 256);
    for (let y = 12; y < 244; y += 22) {
      for (let x = 10; x < 118; x += 22) {
        const lit = Math.random() > 0.35;
        ctx.fillStyle = lit
          ? (Math.random() > 0.25 ? "#fde68a" : "#bae6fd")
          : "#161d27";
        ctx.fillRect(x, y, 14, 14);
      }
    }
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    return tex;
  }

  build() {
    // Sky & Atmospheric Lighting
    this.scene.background = new THREE.Color(0x87b5e5);
    this.scene.fog = new THREE.FogExp2(0x9ec0e6, 0.0014);

    const hemi = new THREE.HemisphereLight(0xdbeafe, 0x334155, 0.95);
    this.scene.add(hemi);

    const sun = new THREE.DirectionalLight(0xfff4db, 1.85);
    sun.position.set(120, 210, 95);
    sun.castShadow = true;
    sun.shadow.mapSize.set(1024, 1024);
    sun.shadow.camera.near = 10;
    sun.shadow.camera.far = 520;
    const d = 160;
    sun.shadow.camera.left = -d;
    sun.shadow.camera.right = d;
    sun.shadow.camera.top = d;
    sun.shadow.camera.bottom = -d;
    this.scene.add(sun);
    this.sunLight = sun;

    // Base World Ground (3.6km x 3.6km)
    const groundGeo = new THREE.PlaneGeometry(3800, 3800);
    const groundMat = new THREE.MeshStandardMaterial({
      color: 0x3d483b,
      roughness: 0.94,
    });
    const ground = new THREE.Mesh(groundGeo, groundMat);
    ground.rotation.x = -Math.PI / 2;
    ground.receiveShadow = true;
    this.scene.add(ground);

    // Harbor Ocean south-east of Port
    const oceanGeo = new THREE.PlaneGeometry(2400, 1400);
    const oceanMat = new THREE.MeshStandardMaterial({
      color: 0x0ea5e9,
      roughness: 0.22,
      metalness: 0.35,
    });
    const ocean = new THREE.Mesh(oceanGeo, oceanMat);
    ocean.rotation.x = -Math.PI / 2;
    ocean.position.set(900, 0.03, -1550);
    this.scene.add(ocean);

    // District Zones & Landmarks
    this.buildDistrictZones();
    this.buildRoadNetwork();
    this.buildDowntownBlocks();
    this.buildAirportAndMilitary();
    this.buildInteriorsAndBeacons();
    this.populateInteractiveProps();
  }

  buildDistrictZones() {
    const zoneColors = {
      district_downtown: 0x475569,
      district_hotel: 0x64748b,
      district_showroom: 0x334155,
      district_market: 0x57534e,
      district_restaurant: 0x52525b,
      district_port: 0x4b5563,
      district_airport: 0x3f4956,
      district_military: 0x3f4d3b,
      district_residential: 0x4b5e47,
      district_slums: 0x5c4d3c,
      district_farm: 0x4d6b35,
      district_secret: 0x27272a,
    };

    for (const dist of this.data.districts) {
      const cx = dist.centre?.x ?? 0;
      const cz = dist.centre?.y ?? 0;
      const sx = dist.size?.x ?? 300;
      const sz = dist.size?.y ?? 300;
      const pad = new THREE.Mesh(
        new THREE.PlaneGeometry(sx, sz),
        new THREE.MeshStandardMaterial({
          color: zoneColors[dist.districtId] || 0x475569,
          roughness: 0.9,
        })
      );
      pad.rotation.x = -Math.PI / 2;
      pad.position.set(cx, 0.02, cz);
      pad.receiveShadow = true;
      this.scene.add(pad);
    }
  }

  buildRoadNetwork() {
    const roadMatNS = new THREE.MeshStandardMaterial({
      map: this.roadTexture,
      roughness: 0.85,
    });
    const texEW = this.roadTexture.clone();
    texEW.needsUpdate = true;
    const roadMatEW = new THREE.MeshStandardMaterial({
      map: texEW,
      roughness: 0.85,
    });

    // Major Downtown & Arterial Grid
    const coords = [-240, -160, -80, 0, 80, 160, 240];
    for (const c of coords) {
      const ns = new THREE.Mesh(new THREE.PlaneGeometry(18, 900), roadMatNS);
      ns.rotation.x = -Math.PI / 2;
      ns.position.set(c, 0.05, 0);
      ns.receiveShadow = true;
      this.scene.add(ns);

      const ew = new THREE.Mesh(new THREE.PlaneGeometry(18, 900), roadMatEW);
      ew.rotation.x = -Math.PI / 2;
      ew.rotation.z = Math.PI / 2;
      ew.position.set(0, 0.055, c);
      ew.receiveShadow = true;
      this.scene.add(ew);
    }

    // Highway connectors to Airport (1100, 700), Military (600, 1200), Port (900, -900)
    const highways = [
      { x: 550, z: 350, len: 1350, rot: Math.atan2(1100, 700) },
      { x: 300, z: 600, len: 1380, rot: Math.atan2(600, 1200) },
      { x: 450, z: -450, len: 1300, rot: Math.atan2(900, -900) },
    ];
    for (const hw of highways) {
      const mesh = new THREE.Mesh(new THREE.PlaneGeometry(20, hw.len), roadMatNS);
      mesh.rotation.x = -Math.PI / 2;
      mesh.rotation.z = -hw.rot;
      mesh.position.set(hw.x, 0.045, hw.z);
      this.scene.add(mesh);
    }
  }

  buildDowntownBlocks() {
    const texLoader = new THREE.TextureLoader();
    const facadeUrls = Object.values(this.data.buildingFacades || {});
    const palette = [0x64748b, 0x78716c, 0x475569, 0x94a3b8, 0x6b7280, 0x52525b];

    const gridCenters = [-200, -120, -40, 40, 120, 200];
    let idx = 0;

    for (const bx of gridCenters) {
      for (const bz of gridCenters) {
        // Keep central spawn plaza open around (0, 0)
        if (Math.abs(bx) <= 45 && Math.abs(bz) <= 45 && bx === -40 && bz === 40) {
          continue;
        }
        const w = 26 + ((idx * 7) % 18);
        const d = 26 + ((idx * 11) % 18);
        const distFromCenter = Math.hypot(bx, bz);
        const h = distFromCenter < 150 ? 28 + ((idx * 13) % 44) : 14 + ((idx * 9) % 22);

        const winTex = this.windowTexture.clone();
        winTex.needsUpdate = true;
        winTex.repeat.set(Math.max(1, Math.round(w / 10)), Math.max(1, Math.round(h / 12)));

        const mat = new THREE.MeshStandardMaterial({
          color: palette[idx % palette.length],
          map: winTex,
          roughness: 0.72,
          metalness: 0.18,
        });

        const bldg = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
        bldg.position.set(bx, h / 2, bz);
        bldg.castShadow = true;
        bldg.receiveShadow = true;
        this.scene.add(bldg);

        // Roof parapet
        const roof = new THREE.Mesh(
          new THREE.BoxGeometry(w + 1.2, 1.1, d + 1.2),
          new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.8 })
        );
        roof.position.set(bx, h + 0.55, bz);
        this.scene.add(roof);

        // Attach real rendered architectural billboard sign/facade on select buildings
        if (facadeUrls.length > 0 && idx % 3 === 0) {
          const url = facadeUrls[(idx / 3) % facadeUrls.length | 0];
          texLoader.load(url, (tex) => {
            tex.colorSpace = THREE.SRGBColorSpace;
            const sign = new THREE.Mesh(
              new THREE.PlaneGeometry(14, 14),
              new THREE.MeshBasicMaterial({ map: tex, transparent: true, alphaTest: 0.15 })
            );
            sign.position.set(bx, 8, bz + d / 2 + 0.25);
            this.scene.add(sign);
          });
        }

        this.buildingColliders.push({
          minX: bx - w / 2 - 0.6,
          maxX: bx + w / 2 + 0.6,
          minZ: bz - d / 2 - 0.6,
          maxZ: bz + d / 2 + 0.6,
          height: h,
        });

        // Stylized palm/street trees on block corners
        this.spawnTree(bx + w / 2 + 3.2, bz + d / 2 + 3.2);
        idx++;
      }
    }
  }

  spawnTree(x, z) {
    const group = new THREE.Group();
    const trunk = new THREE.Mesh(
      new THREE.CylinderGeometry(0.22, 0.34, 4.8, 7),
      new THREE.MeshStandardMaterial({ color: 0x6b4f35, roughness: 0.9 })
    );
    trunk.position.y = 2.4;
    trunk.castShadow = true;
    group.add(trunk);

    const crown = new THREE.Mesh(
      new THREE.DodecahedronGeometry(2.1, 0),
      new THREE.MeshStandardMaterial({ color: 0x2d6a4f, roughness: 0.8 })
    );
    crown.position.y = 5.2;
    crown.castShadow = true;
    group.add(crown);

    group.position.set(x, 0, z);
    this.scene.add(group);
  }

  buildAirportAndMilitary() {
    // Airport Runway at (1100, 700)
    const runway = new THREE.Mesh(
      new THREE.PlaneGeometry(760, 48),
      new THREE.MeshStandardMaterial({ color: 0x1e242b, roughness: 0.85 })
    );
    runway.rotation.x = -Math.PI / 2;
    runway.position.set(1100, 0.06, 700);
    this.scene.add(runway);

    // Airport Control Tower
    const tower = new THREE.Mesh(
      new THREE.CylinderGeometry(6, 8, 46, 12),
      new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.5 })
    );
    tower.position.set(1040, 23, 640);
    tower.castShadow = true;
    this.scene.add(tower);

    // Military Base Hangars at (600, 1200)
    for (let i = 0; i < 3; i++) {
      const hangar = new THREE.Mesh(
        new THREE.BoxGeometry(36, 14, 24),
        new THREE.MeshStandardMaterial({ color: 0x4b5320, roughness: 0.82 })
      );
      hangar.position.set(550 + i * 52, 7, 1235);
      hangar.castShadow = true;
      this.scene.add(hangar);
    }
  }

  buildInteriorsAndBeacons() {
    // Mission Waypoint Beacon (golden light pillar)
    const beaconGeo = new THREE.CylinderGeometry(2.2, 2.2, 45, 16, 1, true);
    const beaconMat = new THREE.MeshBasicMaterial({
      color: 0xf5b027,
      transparent: true,
      opacity: 0.36,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    this.missionBeacon = new THREE.Mesh(beaconGeo, beaconMat);
    this.missionBeacon.position.set(14, 22.5, 6);
    this.scene.add(this.missionBeacon);

    // Enterable Interior Doorway Markers
    for (const info of this.data.interiors || []) {
      const ring = new THREE.Mesh(
        new THREE.CylinderGeometry(1.6, 1.6, 3.2, 16, 1, true),
        new THREE.MeshBasicMaterial({
          color: 0x2ec4b6,
          transparent: true,
          opacity: 0.55,
          side: THREE.DoubleSide,
        })
      );
      ring.position.set(info.pos.x, 1.6, info.pos.z);
      this.scene.add(ring);
      this.interiorMarkers.push({ info, mesh: ring });
    }
  }

  enhancePropMaterials(root, primaryHex = null, accentHex = null) {
    let idx = 0;
    root.traverse((n) => {
      if (!n.isMesh) return;
      n.castShadow = true;
      n.receiveShadow = true;
      if (n.geometry && !n.geometry.attributes.normal) {
        n.geometry.computeVertexNormals();
      }
      const hasVertexColors = Boolean(n.geometry?.attributes?.color);
      if (primaryHex) {
        const chosen = idx % 2 === 0 ? primaryHex : (accentHex || primaryHex);
        n.material = new THREE.MeshStandardMaterial({
          color: new THREE.Color(chosen),
          roughness: 0.42,
          metalness: 0.28,
        });
      } else if (n.material) {
        const mats = Array.isArray(n.material) ? n.material : [n.material];
        for (const m of mats) {
          if (hasVertexColors) m.vertexColors = true;
          if (typeof m.metalness === "number") m.metalness = Math.min(m.metalness, 0.32);
          if (typeof m.roughness === "number") m.roughness = Math.max(m.roughness, 0.3);
          m.needsUpdate = true;
        }
      }
      idx++;
    });
  }

  populateInteractiveProps() {
    // 1. Bright Hazard Red & Yellow Explosive Barrels
    const barrelCoords = [
      [14, -12], [-18, 16], [42, -12], [-58, -42],
      [62, 18], [95, -20], [585, 1195], [610, 1195], [1075, 680],
    ];
    for (const [x, z] of barrelCoords) {
      const grp = new THREE.Group();
      const drum = new THREE.Mesh(
        new THREE.CylinderGeometry(0.48, 0.48, 1.28, 16),
        new THREE.MeshStandardMaterial({ color: 0xef4444, roughness: 0.36, metalness: 0.25 })
      );
      drum.position.y = 0.64;
      drum.castShadow = true;
      grp.add(drum);

      const stripe = new THREE.Mesh(
        new THREE.CylinderGeometry(0.5, 0.5, 0.26, 16),
        new THREE.MeshStandardMaterial({
          color: 0xfacc15,
          emissive: 0xca8a04,
          emissiveIntensity: 0.25,
          roughness: 0.35,
        })
      );
      stripe.position.y = 0.68;
      grp.add(stripe);

      const lid = new THREE.Mesh(
        new THREE.CylinderGeometry(0.5, 0.5, 0.08, 16),
        new THREE.MeshStandardMaterial({ color: 0x1f2937, metalness: 0.5, roughness: 0.4 })
      );
      lid.position.y = 1.28;
      grp.add(lid);

      grp.position.set(x, 0, z);
      this.scene.add(grp);
      this.explosiveBarrels.push({ mesh: grp, x, z, alive: true });
    }

    // 2. Vivid Cyan Banking ATMs with Glowing Emerald Screen
    const atmCoords = [[-12, -16], [26, 28], [-92, 14], [142, 138]];
    for (const [x, z] of atmCoords) {
      const grp = new THREE.Group();
      const body = new THREE.Mesh(
        new THREE.BoxGeometry(0.95, 1.95, 0.82),
        new THREE.MeshStandardMaterial({ color: 0x0284c7, roughness: 0.32, metalness: 0.25 })
      );
      body.position.y = 0.975;
      body.castShadow = true;
      grp.add(body);

      const screen = new THREE.Mesh(
        new THREE.PlaneGeometry(0.62, 0.46),
        new THREE.MeshBasicMaterial({ color: 0x10b981 })
      );
      screen.position.set(0, 1.32, 0.42);
      grp.add(screen);

      const topper = new THREE.Mesh(
        new THREE.BoxGeometry(1.0, 0.24, 0.88),
        new THREE.MeshBasicMaterial({ color: 0xfacc15 })
      );
      topper.position.y = 2.04;
      grp.add(topper);

      grp.position.set(x, 0, z);
      this.scene.add(grp);
      this.atms.push({ mesh: grp, x, z, cooldown: 0 });
    }

    // 3. Colorful Rotating Street Loot Pickups (Weapons, Medkits, Armor, Cash)
    const pickups = [
      { x: -6, z: 16, kind: "weapon", weaponId: "wpn_ak_rifle", color: 0xf97316 },
      { x: 10, z: -4, kind: "weapon", weaponId: "wpn_combat_shotgun", color: 0xef4444 },
      { x: -16, z: -6, kind: "weapon", weaponId: "wpn_rocket_launcher", color: 0xeab308 },
      { x: 20, z: 18, kind: "weapon", weaponId: "wpn_minigun", color: 0xa855f7 },
      { x: -4, z: -18, kind: "health", color: 0x22c55e },
      { x: 16, z: 4, kind: "armor", color: 0x38bdf8 },
      { x: -24, z: 8, kind: "cash", color: 0x10b981 },
    ];
    for (const p of pickups) {
      const grp = new THREE.Group();
      if (p.kind === "health") {
        const box = new THREE.Mesh(
          new THREE.BoxGeometry(0.75, 0.55, 0.55),
          new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.3 })
        );
        const cross = new THREE.Mesh(
          new THREE.BoxGeometry(0.45, 0.6, 0.58),
          new THREE.MeshBasicMaterial({ color: 0xef4444 })
        );
        grp.add(box, cross);
      } else if (p.kind === "armor") {
        const vest = new THREE.Mesh(
          new THREE.OctahedronGeometry(0.48, 0),
          new THREE.MeshStandardMaterial({ color: 0x0ea5e9, emissive: 0x0284c7, emissiveIntensity: 0.35, roughness: 0.25 })
        );
        grp.add(vest);
      } else if (p.kind === "cash") {
        const stack = new THREE.Mesh(
          new THREE.BoxGeometry(0.75, 0.35, 0.48),
          new THREE.MeshStandardMaterial({ color: 0x10b981, emissive: 0x059669, emissiveIntensity: 0.3, roughness: 0.35 })
        );
        grp.add(stack);
      } else {
        const crate = new THREE.Mesh(
          new THREE.BoxGeometry(0.95, 0.42, 0.52),
          new THREE.MeshStandardMaterial({ color: p.color, emissive: p.color, emissiveIntensity: 0.22, roughness: 0.32 })
        );
        const barrel = new THREE.Mesh(
          new THREE.CylinderGeometry(0.08, 0.08, 1.15, 8),
          new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.6, roughness: 0.3 })
        );
        barrel.rotation.z = Math.PI / 2;
        barrel.position.y = 0.26;
        grp.add(crate, barrel);
      }
      grp.position.set(p.x, 0.95, p.z);
      this.scene.add(grp);

      const ring = new THREE.Mesh(
        new THREE.RingGeometry(0.65, 0.95, 20),
        new THREE.MeshBasicMaterial({ color: p.color, side: THREE.DoubleSide, transparent: true, opacity: 0.75 })
      );
      ring.rotation.x = -Math.PI / 2;
      ring.position.set(p.x, 0.08, p.z);
      this.scene.add(ring);

      this.lootPickups.push({
        mesh: grp,
        ring,
        x: p.x,
        z: p.z,
        kind: p.kind,
        weaponId: p.weaponId || null,
        cooldown: 0,
      });
    }

    // 4. Streetlights & Colorful Cafe Umbrellas along Downtown Boulevard
    for (const z of [-60, -20, 20, 60]) {
      for (const side of [-9.8, 9.8]) {
        const pole = new THREE.Mesh(
          new THREE.CylinderGeometry(0.1, 0.14, 6.2, 6),
          new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.6, roughness: 0.4 })
        );
        pole.position.set(side, 3.1, z);
        const bulb = new THREE.Mesh(
          new THREE.SphereGeometry(0.28, 8, 8),
          new THREE.MeshBasicMaterial({ color: 0xfef08a })
        );
        bulb.position.set(side > 0 ? side - 0.8 : side + 0.8, 6.1, z);
        this.scene.add(pole, bulb);
      }
    }

    // 5. Textured Hero Props (UAV Station & Cafe Table with computed normals)
    if (this.data.props?.uav_station) {
      this.loader.load(this.data.props.uav_station, (gltf) => {
        this.enhancePropMaterials(gltf.scene);
        gltf.scene.position.set(-8, 0, -10);
        this.scene.add(gltf.scene);
      });
    }
    if (this.data.props?.cafe_table) {
      this.loader.load(this.data.props.cafe_table, (gltf) => {
        this.enhancePropMaterials(gltf.scene);
        gltf.scene.position.set(-28, 0, -20);
        this.scene.add(gltf.scene);
      });
    }
  }

  resolveCircleAABB(x, z, radius) {
    let rx = x;
    let rz = z;
    for (let i = 0; i < this.buildingColliders.length; i++) {
      const b = this.buildingColliders[i];
      if (rx + radius < b.minX || rx - radius > b.maxX || rz + radius < b.minZ || rz - radius > b.maxZ) {
        continue;
      }
      const cx = Math.max(b.minX, Math.min(rx, b.maxX));
      const cz = Math.max(b.minZ, Math.min(rz, b.maxZ));
      let dx = rx - cx;
      let dz = rz - cz;
      const distSq = dx * dx + dz * dz;
      if (distSq < radius * radius) {
        const dist = Math.sqrt(distSq) || 0.001;
        const push = radius - dist;
        rx += (dx / dist) * push;
        rz += (dz / dist) * push;
      }
    }
    return { x: rx, z: rz, hit: rx !== x || rz !== z };
  }
}
