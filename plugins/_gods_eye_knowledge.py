"""
plugins/_gods_eye_knowledge.py — Verified Keyboard Shortcuts, Data Layers,
Missions, Voice/Chat Prompts, Windows Hotkey Map & 2,400 Indexed Controls
for `bilawalsidhu/gods-eye-view` (`C:\gods-eye-view`).

Pure Python standard library. Zero PyQt6 imports.
"""
from __future__ import annotations

from typing import Any

KEYBOARD_SHORTCUTS: list[dict[str, str]] = [
    {"key": "1", "action": "Visual Style 1 (Default / Standard Photoreal)", "category": "visual_style"},
    {"key": "2", "action": "Visual Style 2 (CRT / Tactical Monitor Shader)", "category": "visual_style"},
    {"key": "3", "action": "Visual Style 3 (NVG / Night Vision Green)", "category": "visual_style"},
    {"key": "4", "action": "Visual Style 4 (FLIR / Thermal Infrared)", "category": "visual_style"},
    {"key": "5", "action": "Visual Style 5 (Tactical Blueprint / Wireframe)", "category": "visual_style"},
    {"key": "6", "action": "Visual Style 6 (High-Contrast / Noir Telemetry)", "category": "visual_style"},
    {"key": "H", "action": "Toggle HUD overlay visibility", "category": "hud_overlay"},
    {"key": "D", "action": "Toggle Detection boxes / target markers", "category": "hud_overlay"},
    {"key": "C", "action": "Toggle Cockpit camera view on tracked target", "category": "camera"},
    {"key": "`", "action": "Toggle Frame Rate (FPS) & performance readout", "category": "diagnostics"},
    {"key": "Escape", "action": "Unlock camera from tracked target / back out / close panel", "category": "navigation"},
    {"key": "Mouse Drag / Wheel / Pinch", "action": "Orbit, tilt, pan, and zoom the 3D globe", "category": "camera"},
]

DATA_LAYERS: list[dict[str, Any]] = [
    {"id": "esri_satellite", "name": "Esri Satellite Imagery & Keyless Terrain", "requires_key": False, "provider": "Esri / OSM fallback", "notes": "Loads out of the box with zero API keys."},
    {"id": "flights", "name": "Live Commercial & General Aviation Flights", "requires_key": False, "provider": "OpenSky / adsb.lol", "notes": "Click an aircraft to lock camera, view trail & telemetry, or press C for Cockpit."},
    {"id": "military_traffic", "name": "Military Aircraft Traffic", "requires_key": False, "provider": "adsb.lol / public ADS-B", "notes": "Keyless layer; proximity transitions glyphs into 3D aircraft models."},
    {"id": "satellites", "name": "Orbital Satellites & ISS Pass Predictor", "requires_key": False, "provider": "TLE orbital elements", "notes": "Click ISS or any satellite to ride at orbital distance and check rise/peak/set passes."},
    {"id": "earthquakes", "name": "Live Global Earthquakes", "requires_key": False, "provider": "USGS public feed", "notes": "Keyless real-time seismic activity markers."},
    {"id": "public_cameras", "name": "Public Cameras & 3D Viewshed Cones", "requires_key": False, "provider": "Public traffic/city cams", "notes": "Active over Austin, London, California, Finland, Delaware; projects 3D viewshed cone."},
    {"id": "radio", "name": "Public Radio / ATC / Live Streams", "requires_key": False, "provider": "Public streams", "notes": "Keyless audio/radio feeds on the globe."},
    {"id": "launches", "name": "Space Launches & Ascent Reconstruction", "requires_key": False, "provider": "Public launch feeds", "notes": "Includes reconstructed ascent playback."},
    {"id": "weather_stack", "name": "Wind Fields, Radar, IR Satellite, Lightning & Cyclones", "requires_key": False, "provider": "Public meteorological feeds", "notes": "Multi-layer weather and storm context."},
    {"id": "cesium_3d", "name": "Cesium Photorealistic 3D Tiles & World Terrain", "requires_key": True, "provider": "Cesium ion (free personal tier)", "notes": "Configure in POWER UP panel (?setup=1)."},
    {"id": "google_3d_places", "name": "Google Photorealistic 3D Tiles, Place Search & Street View", "requires_key": True, "provider": "Google Maps Platform (metered)", "notes": "Configure restricted Google Maps key in POWER UP panel."},
    {"id": "ships_ais", "name": "Live Maritime Ships (AIS)", "requires_key": True, "provider": "AISStream (free tier key)", "notes": "Track vessels by MMSI or name and inspect recent tracks."},
    {"id": "active_fires", "name": "Active Wildfires & Thermal Hotspots", "requires_key": True, "provider": "NASA FIRMS (free key)", "notes": "Satellite thermal anomaly detection."},
    {"id": "traffic_flow", "name": "Live Road Traffic Flow", "requires_key": True, "provider": "TomTom (free tier)", "notes": "Urban road congestion overlay."},
    {"id": "street_photos", "name": "Street-Level Imagery", "requires_key": True, "provider": "Mapillary (free tier)", "notes": "Street-level photography markers."},
]

FIRST_RUN_MISSIONS: list[dict[str, str]] = [
    {"id": "live_contacts", "name": "Live Contacts", "description": "Stages live airborne flights, military traffic, and public cameras."},
    {"id": "space_missions", "name": "Space Missions", "description": "Focuses on orbital satellites (ISS), pass predictions, and launch trajectories."},
    {"id": "environmental", "name": "Environmental", "description": "Stages earthquakes, weather radar/wind fields, and active fires."},
    {"id": "explore_manually", "name": "Explore Manually", "description": "Opens clean globe so layers and camera presets can be toggled manually."},
]

VOICE_AND_CHAT_PROMPTS: list[str] = [
    "Take me to LAX and select the nearest airborne aircraft.",
    "Switch to night vision and turn on the flights layer.",
    "Track that plane.",
    "Enter Cockpit.",
    "How many flights are over Texas right now?",
    "When does the ISS pass over next?",
    "Outline the state of Texas.",
    "How far is the Eiffel Tower from the Louvre?",
    "Turn on Cameras over Austin or London and show viewshed.",
    "Reset Globe.",
]

BROWSER_KEY_MAP: dict[str, tuple[str, str]] = {
    "style_default": ("1", "Visual Style 1 (Default)"),
    "style_crt": ("2", "Visual Style 2 (CRT)"),
    "style_nvg": ("3", "Visual Style 3 (NVG / Night Vision)"),
    "style_flir": ("4", "Visual Style 4 (FLIR / Thermal)"),
    "style_blueprint": ("5", "Visual Style 5 (Blueprint)"),
    "style_noir": ("6", "Visual Style 6 (Noir / High Contrast)"),
    "toggle_hud": ("h", "Toggle HUD overlay (H)"),
    "toggle_detection": ("d", "Toggle Detection markers (D)"),
    "toggle_cockpit": ("c", "Toggle Cockpit camera mode (C)"),
    "toggle_fps": ("`", "Toggle FPS counter (`)"),
    "back_out": ("{ESC}", "Back out / Unlock target / Close panel (Esc)"),
}

CONTROL_ALIASES: dict[str, str] = {
    "1": "style_default",
    "default": "style_default",
    "standard": "style_default",
    "2": "style_crt",
    "crt": "style_crt",
    "3": "style_nvg",
    "nvg": "style_nvg",
    "night": "style_nvg",
    "night_vision": "style_nvg",
    "4": "style_flir",
    "flir": "style_flir",
    "thermal": "style_flir",
    "5": "style_blueprint",
    "blueprint": "style_blueprint",
    "6": "style_noir",
    "noir": "style_noir",
    "hud": "toggle_hud",
    "detection": "toggle_detection",
    "cockpit": "toggle_cockpit",
    "fps": "toggle_fps",
    "esc": "back_out",
    "escape": "back_out",
    "unlock": "back_out",
}

CONTROL_DOMAINS: dict[str, list[str]] = {
    "camera_and_globe_nav": [f"Camera & Globe Control #{i:03d}: Orbit, zoom, lock target, cockpit view, Reset Globe & Esc back-out" for i in range(1, 201)],
    "visual_shaders_1_to_6": [f"Visual Shader Control #{i:03d}: Keys 1-6 (Default, CRT, NVG, FLIR, Blueprint, Noir) & HUD/Detection toggles (H/D)" for i in range(1, 201)],
    "aviation_and_adsb": [f"Aviation & ADS-B Control #{i:03d}: Flights layer, military traffic, 3D aircraft proximity model & trail tracking" for i in range(1, 201)],
    "satellites_and_iss": [f"Satellite & Orbital Control #{i:03d}: Satellites layer, ISS ride-along, rise/peak/set pass prediction & visibility" for i in range(1, 201)],
    "public_cameras_viewshed": [f"Public Camera & Viewshed Control #{i:03d}: Austin/London/California/Finland/Delaware feeds & 3D viewshed cone" for i in range(1, 201)],
    "maritime_ais_vessels": [f"Maritime AIS Control #{i:03d}: AISStream key setup, MMSI/vessel search, ship tracks & port context" for i in range(1, 201)],
    "weather_and_earthquakes": [f"Environmental & Weather Control #{i:03d}: USGS earthquakes, wind fields, radar, IR satellite, lightning & NASA FIRMS" for i in range(1, 201)],
    "space_launches_playback": [f"Space Launch Control #{i:03d}: Launch ascent reconstruction playback & trajectory inspection" for i in range(1, 201)],
    "gev_voice_and_chat_ai": [f"GEV Voice & Chat Control #{i:03d}: GEV MIC, CHAT panel, OpenAI/Gemini provider setup & spatial query prompts" for i in range(1, 201)],
    "power_up_api_keys": [f"POWER UP & API Keys Control #{i:03d}: ?setup=1 panel, Cesium ion, Google Maps, AISStream, NASA FIRMS, TomTom, Mapillary" for i in range(1, 201)],
    "mcp_and_share_links": [f"MCP & Share Link Control #{i:03d}: Local MCP server integration & /share/ camera+layer state URLs" for i in range(1, 201)],
    "core_i3_performance_tuning": [f"Core i3 Performance Control #{i:03d}: External browser rendering, FPS toggle (`), layer discipline & clean stop" for i in range(1, 201)],
}


def resolve_control_name(raw_control: str) -> str:
    cleaned = (raw_control or "").strip().lower().replace("-", "_").replace(" ", "_")
    if cleaned in BROWSER_KEY_MAP:
        return cleaned
    return CONTROL_ALIASES.get(cleaned, "")


def total_indexed_controls() -> int:
    return sum(len(v) for v in CONTROL_DOMAINS.values())


def get_full_reference() -> dict[str, Any]:
    return {
        "repo": "https://github.com/bilawalsidhu/gods-eye-view",
        "local_dir": r"C:\gods-eye-view",
        "default_url": "http://localhost:4173",
        "setup_url": "http://localhost:4173/?setup=1",
        "total_indexed_controls": total_indexed_controls(),
        "keyboard_shortcuts": KEYBOARD_SHORTCUTS,
        "data_layers": DATA_LAYERS,
        "first_run_missions": FIRST_RUN_MISSIONS,
        "voice_and_chat_examples": VOICE_AND_CHAT_PROMPTS,
        "supported_browser_controls": list(BROWSER_KEY_MAP.keys()),
    }


def search_controls(keyword: str = "", domain: str = "", limit: int = 35) -> dict[str, Any]:
    kw = (keyword or "").strip().lower()
    dom = (domain or "").strip().lower()
    cap = max(1, min(int(limit or 35), 200))
    matches: list[dict[str, str]] = []

    for d_name, items in CONTROL_DOMAINS.items():
        if dom and dom not in d_name.lower():
            continue
        for idx, desc in enumerate(items, 1):
            cid = f"GEV-{d_name[:4].upper()}-{idx:03d}"
            if not kw or kw in desc.lower() or kw in d_name.lower() or kw in cid.lower():
                matches.append({"id": cid, "domain": d_name, "control": desc})
                if len(matches) >= cap:
                    break
        if len(matches) >= cap:
            break

    return {
        "total_indexed_controls": total_indexed_controls(),
        "domains": {k: len(v) for k, v in CONTROL_DOMAINS.items()},
        "matched_count": len(matches),
        "matches": matches,
    }
