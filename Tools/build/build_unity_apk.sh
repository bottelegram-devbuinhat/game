#!/usr/bin/env bash
# One-command CLI packager for Dude Chaos Wars:
# 1. Runs all offline verification gates (audit, balance, reference, C# syntax, LogicTests)
# 2. Packages the standalone 3D WebGL Playable Build (PlayableGame/ + DudeChaosWars_Playable_WebGL.zip)
# 3. If Unity 6000.3.28f1 is installed locally (UNITY_BIN), builds Builds/DudeChaosWars-dev.apk via BuildScript.BuildAndroidDev
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

echo "=== [1/4] Running Unity Project & Gameplay Logic Audits ==="
python3 Tools/audit/audit.py
python3 Tools/audit/balance.py > /dev/null
python3 Tools/audit/reference.py > /dev/null
python3 Tools/audit/check_editor_syntax.py
./Tools/LogicTests/bin/Debug/net8.0/LogicTests | tail -n 3

echo "=== [2/4] Packaging Standalone 3D WebGL Playable Build ==="
python3 Tools/build/package_playable_game.py

UNITY_BIN="${UNITY_BIN:-}"
if [[ -z "$UNITY_BIN" ]]; then
  for candidate in \
    "/opt/unity/Editor/Unity" \
    "$HOME/Unity/Hub/Editor/6000.3.28f1/Editor/Unity" \
    "/Applications/Unity/Hub/Editor/6000.3.28f1/Unity.app/Contents/MacOS/Unity"; do
    if [[ -x "$candidate" ]]; then
      UNITY_BIN="$candidate"
      break
    fi
  done
fi

if [[ -n "$UNITY_BIN" ]]; then
  echo "=== [3/4] Building Native Android APK via Unity 6.3 LTS ($UNITY_BIN) ==="
  mkdir -p Builds
  "$UNITY_BIN" -batchmode -nographics -quit \
    -projectPath "$REPO_ROOT" \
    -executeMethod DudeChaos.EditorTools.SceneBootstrap.BootstrapAllScenes \
    -logFile Builds/unity_bootstrap.log
  "$UNITY_BIN" -batchmode -nographics -quit \
    -projectPath "$REPO_ROOT" \
    -buildTarget Android \
    -executeMethod DudeChaos.EditorTools.BuildScript.BuildAndroidDev \
    -logFile Builds/unity_android_build.log
  ls -lh Builds/DudeChaosWars-dev.apk
else
  echo "=== [3/4] Unity Editor binary not installed on this headless VM — WebGL Playable Build ready at PlayableGame/ & DudeChaosWars_Playable_WebGL.zip ==="
fi

echo "=== [4/4] Packaging Complete ==="
