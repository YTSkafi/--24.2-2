import obspython as obs

import os
import json
import time
import wave
import math
import queue
import threading
import urllib.request
import urllib.error
import traceback
import asyncio
import audioop
import re
import ctypes
import io
import base64
import random
import websockets
import sounddevice as sd

from vosk import Model, KaldiRecognizer
from piper import PiperVoice

BASE_DIR = r"/"
PIPER_MODEL = os.path.join(BASE_DIR, "resourse/models/ru_RU-irina-medium.onnx")
VOICE_FILE = os.path.join(BASE_DIR, "voice.wav")
TEMP_VOICE_FILE = os.path.join(BASE_DIR, "_voice_temp.wav")
VOSK_MODEL_PATH = os.path.join(BASE_DIR, "vosk-model-small-ru")
SETTINGS_FILE = os.path.join(BASE_DIR, "ai_avatar_voice_settings.json")
RELAY_BASE_URL = "https://api.tokenmix.ai/v1"
DEFAULT_RELAY_MODEL = "gpt-5.6-luna"
VALID_EMOTIONS = (("neutral", "Нейтральное"), ("stupid", "Непонимание"), ("steep", "Уверенность"), ("praises", "Хвалит"), ("happy", "Радость"), ("angry", "Злость"))
DEFAULT_SETTINGS = {
    "source_name": "AI Voice",
    "relay_api_key": "",
    "relay_base_url": "https://api.tokenmix.ai/v1",
    "relay_model": DEFAULT_RELAY_MODEL,
    "custom_model": "",
    "input_mode": "text",
    "manual_text": "",
    "emotion_items_json": "[{\"key\":\"neutral\",\"label\":\"Нейтральное\",\"path\":\"\"},{\"key\":\"stupid\",\"label\":\"Непонимание\",\"path\":\"\"},{\"key\":\"steep\",\"label\":\"Уверенность\",\"path\":\"\"},{\"key\":\"praises\",\"label\":\"Хвалит\",\"path\":\"\"},{\"key\":\"happy\",\"label\":\"Радость\",\"path\":\"\"},{\"key\":\"angry\",\"label\":\"Злость\",\"path\":\"\"}]",
    "emotion_selected_key": "neutral",
    "emotion_editor_key": "neutral",
    "emotion_editor_label": "Нейтральное",
    "emotion_editor_path": "",
    "periodic_enabled": False,
    "periodic_interval_minutes": 8,
    "periodic_recent_responses_json": "{}",
    "periodic_items_json": "[{\"name\":\"Интересный факт\",\"prompt\":\"Расскажи один короткий, проверяемый и необычный факт. Не выдумывай сомнительные сведения.\",\"chance\":40,\"enabled\":true},{\"name\":\"Шутка\",\"prompt\":\"Расскажи короткую оригинальную шутку без смайликов.\",\"chance\":35,\"enabled\":true},{\"name\":\"Тема для разговора\",\"prompt\":\"Начни короткую интересную тему для разговора со зрителями стрима.\",\"chance\":25,\"enabled\":true}]",
    "periodic_selected_name": "Интересный факт",
    "periodic_editor_name": "Интересный факт",
    "periodic_editor_prompt": "Расскажи один короткий, проверяемый и необычный факт. Не выдумывай сомнительные сведения.",
    "periodic_editor_chance": 40,
    "periodic_editor_enabled": True,
    "system_prompt": (
        "Ты AI-персонаж на стриме. "
        "Общайся естественно и живо на русском языке. "
        "Отвечай коротко и разговорно, обычно 1-3 предложения. "
        "Не используй Markdown, списки или смайлики/эмодзи. "
        "Не описывай свои действия и не пиши служебные комментарии. "
        "Не пиши теги вроде <think> и не повторяй вопрос пользователя. "
        "Отвечай непосредственно на сказанное."
    ),
    "speech_enabled": True,
    "listen_by_hotkey": False,
    "microphone": "",
    "sample_rate_mode": "auto",
    "speech_cooldown": 0.8,
    "min_text_length": 2,
    "stop_words": "стоп\nзамолчи\nхватит говорить\nтише",
    "avatar_path": "resourse/images/ai_avatar.png",
    "emotion_neutral_path": "",
    "threshold": 0.035,
    "max_volume": 0.20,
    "min_jump": 0.0,
    "max_jump": 55.0,
    "max_rotation": 7.5,
    "smoothing": 0.65,
    "attack": 0,
    "release": 140,
    "max_scale": 1.04,
    "margin_left": 0,
    "margin_right": 0,
    "margin_top": 0,
    "margin_bottom": 0,
    "ws_port": 8764,
    "send_interval": 16
}
SETTINGS = DEFAULT_SETTINGS.copy()
SETTINGS_SAVE_LOCK = threading.RLock()
EDITOR_ONLY_KEYS = {
    "emotion_editor_key", "emotion_editor_label", "emotion_editor_path",
    "periodic_editor_name", "periodic_editor_prompt",
    "periodic_editor_chance", "periodic_editor_enabled",
    "emotion_selected_key", "periodic_selected_name"
}
SCRIPT_OWNED_KEYS = {"emotion_items_json", "periodic_items_json", "periodic_recent_responses_json"}
UI_ONLY_KEYS = EDITOR_ONLY_KEYS | SCRIPT_OWNED_KEYS
emotion_drafts = {}
periodic_drafts = {}
periodic_history_lock = threading.RLock()
emotion_dropdown_property = None
periodic_dropdown_property = None

def get_emotion_items():
    raw = SETTINGS.get("emotion_items_json", "")
    try:
        items = json.loads(raw) if raw else []
        if isinstance(items, list):
            cleaned = []
            used = set()

            for item in items:
                if not isinstance(item, dict):
                    continue
                key = re.sub(r"[^a-zA-Z0-9_-]", "", str(item.get("key", "")).strip()).lower()
                label = str(item.get("label", key)).strip()
                if not key or not label or key in used:
                    continue
                used.add(key)
                cleaned.append({"key": key, "label": label, "path": str(item.get("path", "") or "")})

            if cleaned:
                return cleaned
    except Exception:
        pass

    return [{"key": k, "label": label, "path": str(SETTINGS.get("emotion_" + k + "_path", "") or "")} for k, label in VALID_EMOTIONS]

def save_emotion_items(items):
    SETTINGS["emotion_items_json"] = json.dumps(items, ensure_ascii=False)
    save_settings()

def get_periodic_items():
    try:
        items = json.loads(SETTINGS.get("periodic_items_json", "[]"))
        if isinstance(items, list):
            return [dict(x) for x in items if isinstance(x, dict)
                    and str(x.get("name", "")).strip()
                    and str(x.get("prompt", "")).strip()]
    except Exception:
        pass
    
    return []

def save_periodic_items(items):
    SETTINGS["periodic_items_json"] = json.dumps(items, ensure_ascii=False)
    save_settings()

def _remember_emotion_draft(settings):
    key = re.sub(r"[^a-zA-Z0-9_-]", "", str(
        obs.obs_data_get_string(settings, "emotion_editor_key") or ""
    ).strip()).lower()
    
    if not key:
        key = str(SETTINGS.get("emotion_editor_key", "neutral") or "neutral").strip().lower()
    
    if key:
        emotion_drafts[key] = {
            "key": key,
            "label": str(obs.obs_data_get_string(settings, "emotion_editor_label") or ""),
            "path": str(obs.obs_data_get_string(settings, "emotion_editor_path") or ""),
        }

def _remember_periodic_draft(settings):
    name = str(obs.obs_data_get_string(settings, "periodic_editor_name") or "").strip()
    if not name:
        name = str(SETTINGS.get("periodic_editor_name", "") or "").strip()
    
    if name:
        try:
            chance = int(obs.obs_data_get_int(settings, "periodic_editor_chance"))
        except Exception:
            chance = int(SETTINGS.get("periodic_editor_chance", 0) or 0)

        periodic_drafts[name.casefold()] = {
            "name": name,
            "prompt": str(obs.obs_data_get_string(settings, "periodic_editor_prompt") or ""),
            "chance": max(0, min(100, chance)),
            "enabled": bool(obs.obs_data_get_bool(settings, "periodic_editor_enabled")),
        }

def refresh_emotion_dropdown(props, selected_key=None):
    global emotion_dropdown_property
    try:
        combo = emotion_dropdown_property
        if not combo:
            combo = obs.obs_properties_get(props, "emotion_selected_key")
        
        if combo:
            obs.obs_property_list_clear(combo)
            for item in get_emotion_items():
                obs.obs_property_list_add_string(combo, f"{item['label']} ({item['key']})", item["key"])
        
        if selected_key:
            SETTINGS["emotion_selected_key"] = selected_key
    except Exception as exc:
        log_error("Не удалось обновить список эмоций: " + str(exc))

def refresh_periodic_dropdown(props, selected_name=None):
    global periodic_dropdown_property
    try:
        combo = periodic_dropdown_property
        if not combo:
            combo = obs.obs_properties_get(props, "periodic_selected_name")

        if combo:
            obs.obs_property_list_clear(combo)
            for item in get_periodic_items():
                name = str(item.get("name", "")).strip()
                if name:
                    obs.obs_property_list_add_string(combo, name, name)

        if selected_name is not None:
            SETTINGS["periodic_selected_name"] = selected_name
    except Exception as exc:
        log_error("Не удалось обновить список периодических запросов: " + str(exc))

def emotion_select_modified(props, prop, settings):
    try:
        _remember_emotion_draft(settings)
        selected = str(obs.obs_data_get_string(settings, "emotion_selected_key") or "")
        item = next((x for x in get_emotion_items() if x["key"] == selected), None)
        
        if item:
            draft = emotion_drafts.get(selected, item)
            SETTINGS["emotion_selected_key"] = selected
            SETTINGS["emotion_editor_key"] = draft.get("key", item["key"])
            SETTINGS["emotion_editor_label"] = draft.get("label", item["label"])
            SETTINGS["emotion_editor_path"] = draft.get("path", item.get("path", ""))
            obs.obs_data_set_string(settings, "emotion_editor_key", SETTINGS["emotion_editor_key"])
            obs.obs_data_set_string(settings, "emotion_editor_label", SETTINGS["emotion_editor_label"])
            obs.obs_data_set_string(settings, "emotion_editor_path", SETTINGS["emotion_editor_path"])
    except Exception as exc:
        log_error("Не удалось выбрать эмоцию: " + str(exc))
        
    return True

def periodic_select_modified(props, prop, settings):
    try:
        _remember_periodic_draft(settings)
        selected = str(obs.obs_data_get_string(settings, "periodic_selected_name") or "")
        item = next((x for x in get_periodic_items() if str(x.get("name", "")) == selected), None)
        
        if item:
            draft = periodic_drafts.get(selected.casefold(), item)
            SETTINGS["periodic_selected_name"] = selected
            SETTINGS["periodic_editor_name"] = str(draft.get("name", item.get("name", "")))
            SETTINGS["periodic_editor_prompt"] = str(draft.get("prompt", item.get("prompt", "")))
            SETTINGS["periodic_editor_chance"] = max(0, min(100, int(draft.get("chance", item.get("chance", 0)) or 0)))
            SETTINGS["periodic_editor_enabled"] = bool(draft.get("enabled", item.get("enabled", True)))
            obs.obs_data_set_string(settings, "periodic_editor_name", SETTINGS["periodic_editor_name"])
            obs.obs_data_set_string(settings, "periodic_editor_prompt", SETTINGS["periodic_editor_prompt"])
            obs.obs_data_set_int(settings, "periodic_editor_chance", SETTINGS["periodic_editor_chance"])
            obs.obs_data_set_bool(settings, "periodic_editor_enabled", SETTINGS["periodic_editor_enabled"])
    except Exception as exc:
        log_error("Не удалось выбрать периодический запрос: " + str(exc))

    return True


def emotion_editor_modified(props, prop, settings):
    try:
        key = re.sub(r"[^a-zA-Z0-9_-]", "", str(obs.obs_data_get_string(settings, "emotion_editor_key") or "").strip()).lower()
        SETTINGS["emotion_editor_key"] = key
        SETTINGS["emotion_editor_label"] = str(obs.obs_data_get_string(settings, "emotion_editor_label") or "")
        SETTINGS["emotion_editor_path"] = str(obs.obs_data_get_string(settings, "emotion_editor_path") or "")
        
        if key:
            emotion_drafts[key] = {"key": key, "label": SETTINGS["emotion_editor_label"], "path": SETTINGS["emotion_editor_path"]}
    except Exception as exc:
        log_error("Ошибка редактирования эмоции: " + str(exc))
    return True

def periodic_editor_modified(props, prop, settings):
    try:
        name = str(obs.obs_data_get_string(settings, "periodic_editor_name") or "").strip()
        prompt = str(obs.obs_data_get_string(settings, "periodic_editor_prompt") or "")
        chance = max(0, min(100, int(obs.obs_data_get_int(settings, "periodic_editor_chance"))))
        enabled = bool(obs.obs_data_get_bool(settings, "periodic_editor_enabled"))
        SETTINGS["periodic_editor_name"] = name
        SETTINGS["periodic_editor_prompt"] = prompt
        SETTINGS["periodic_editor_chance"] = chance
        SETTINGS["periodic_editor_enabled"] = enabled

        if name:
            periodic_drafts[name.casefold()] = {"name": name, "prompt": prompt, "chance": chance, "enabled": enabled}

    except Exception as exc:
        log_error("Ошибка редактирования периодической категории: " + str(exc))
    return True

def add_or_update_emotion(props, prop):
    items = get_emotion_items()
    key = re.sub(r"[^a-zA-Z0-9_-]", "", str(SETTINGS.get("emotion_editor_key", "")).strip()).lower()
    label = str(SETTINGS.get("emotion_editor_label", "")).strip()
    path = str(SETTINGS.get("emotion_editor_path", "") or "").strip()

    if not key or not label:
        log_error("Для эмоции укажи ключ латиницей и название")
        return True
    
    existing = next((x for x in items if x["key"] == key), None)
    item = {"key": key, "label": label, "path": path}

    if existing is None:
        items.append(item)
        log("Добавлена эмоция: " + label + " [" + key + "]")
    else:
        existing.update(item)
        log("Сохранена эмоция: " + label + " [" + key + "]")

    save_emotion_items(items)
    emotion_drafts[key] = {"key": key, "label": label, "path": path}
    SETTINGS["emotion_selected_key"] = key
    SETTINGS["emotion_editor_key"] = key
    SETTINGS["emotion_editor_label"] = label
    SETTINGS["emotion_editor_path"] = path
    refresh_emotion_dropdown(props, key)
    log("Эмоция сохранена в файл настроек")
    return True

def delete_emotion(props, prop):
    key = str(SETTINGS.get("emotion_editor_key", "neutral")).strip().lower()

    if key == "neutral":
        log_error("Нейтральную эмоцию нельзя удалить")
        return True
    
    items = get_emotion_items()
    updated = [x for x in items if x["key"] != key]

    if len(updated) == len(items):
        log_error("Эмоция не найдена: " + key)
        return True
    
    save_emotion_items(updated)
    emotion_drafts.pop(key, None)
    selected = next((x for x in updated if x["key"] == "neutral"), updated[0] if updated else {"key": "neutral", "label": "Нейтральное", "path": ""})
    SETTINGS["emotion_selected_key"] = selected["key"]
    SETTINGS["emotion_editor_key"] = selected["key"]
    SETTINGS["emotion_editor_label"] = selected["label"]
    SETTINGS["emotion_editor_path"] = selected.get("path", "")
    refresh_emotion_dropdown(props, selected["key"])
    log("Эмоция удалена: " + key)

    return True

def add_or_update_periodic_item(props, prop):
    name = str(SETTINGS.get("periodic_editor_name", "")).strip()
    prompt = str(SETTINGS.get("periodic_editor_prompt", "")).strip()

    if not name or not prompt:
        log_error("Укажи название и промпт периодического запроса")
        return True
    
    try:
        chance = max(0, min(100, int(SETTINGS.get("periodic_editor_chance", 0))))
    except (TypeError, ValueError):
        chance = 0

    enabled = bool(SETTINGS.get("periodic_editor_enabled", True))
    items = get_periodic_items()
    existing = next((x for x in items if str(x.get("name", "")).strip().casefold() == name.casefold()), None)
    item = {"name": name, "prompt": prompt, "chance": chance, "enabled": enabled}

    if existing is None:
        items.append(item)
        log("Добавлена категория: " + name)
    else:
        old_name = str(existing.get("name", name))
        existing.update(item)
        if old_name.casefold() != name.casefold():
            with periodic_history_lock:
                try:
                    history = json.loads(SETTINGS.get("periodic_recent_responses_json", "{}"))
                    if old_name in history:
                        history[name] = history.pop(old_name)
                    SETTINGS["periodic_recent_responses_json"] = json.dumps(history, ensure_ascii=False)
                except Exception:
                    pass
        log("Категория сохранена: " + name)
    save_periodic_items(items)
    periodic_drafts[name.casefold()] = {
        "name": name, "prompt": prompt, "chance": chance, "enabled": enabled
    }

    SETTINGS["periodic_selected_name"] = name
    SETTINGS["periodic_editor_name"] = name
    SETTINGS["periodic_editor_prompt"] = prompt
    SETTINGS["periodic_editor_chance"] = chance
    SETTINGS["periodic_editor_enabled"] = enabled
    refresh_periodic_dropdown(props, name)
    log("Категория сохранена в файл настроек")
    return True

def delete_periodic_item(props, prop):
    name = str(SETTINGS.get("periodic_editor_name", "")).strip()

    if not name:
        log_error("Выбери категорию для удаления")
        return True
    items = get_periodic_items()
    updated = [x for x in items if str(x.get("name", "")).strip().casefold() != name.casefold()]

    if len(updated) == len(items):
        log_error("Категория не найдена: " + name)
        return True
    save_periodic_items(updated)
    periodic_drafts.pop(name.casefold(), None)

    with periodic_history_lock:
        try:
            history = json.loads(SETTINGS.get("periodic_recent_responses_json", "{}"))
            history.pop(name, None)
            SETTINGS["periodic_recent_responses_json"] = json.dumps(history, ensure_ascii=False)
            save_settings()
        except Exception as exc:
            log_error("Не удалось очистить историю категории: " + str(exc))
    selected = updated[0] if updated else {"name": "", "prompt": "", "chance": 0, "enabled": True}
    SETTINGS["periodic_selected_name"] = selected["name"]
    SETTINGS["periodic_editor_name"] = selected["name"]
    SETTINGS["periodic_editor_prompt"] = selected["prompt"]
    SETTINGS["periodic_editor_chance"] = int(selected.get("chance", 0))
    SETTINGS["periodic_editor_enabled"] = bool(selected.get("enabled", True))
    refresh_periodic_dropdown(props, selected["name"])
    log("Категория удалена: " + name)

    return True

stop_event = threading.Event()
websocket_stop_event = threading.Event()
stop_event_voice = threading.Event()
speech_thread = None
ai_thread = None
ws_thread = None
speech_queue = queue.Queue(maxsize=100)
ai_queue = queue.Queue(maxsize=20)
ws_loop = None
ws_server = None
ws_clients = set()
avatar_lock = threading.Lock()
avatar_state = {
    "speaking": False,
    "volume": 0.0,
    "jump": 0.0,
    "rotation": 0.0,
    "scale": 1.0,
    "avatar": "",
    "emotion": "neutral",
    "emotion_paths": {},
    "margin_left": 0,
    "margin_right": 0,
    "margin_top": 0,
    "margin_bottom": 0,
}
vosk_model = None
piper_voice = None
worker_started = False
obs_dll = None
obs_meter = None
obs_meter_callback = None
obs_meter_source_name = ""
obs_meter_volume = 0.0
obs_meter_db = -100.0
obs_meter_lock = threading.Lock()
last_meter_retry = 0.0
last_meter_missing_name = ""
obs_get_source_by_name_fn = None
obs_source_release_fn = None
obs_volmeter_create_fn = None
obs_volmeter_destroy_fn = None
obs_volmeter_attach_fn = None
obs_volmeter_detach_fn = None
obs_volmeter_add_callback_fn = None
obs_volmeter_remove_callback_fn = None
obs_db_to_mul_fn = None
stop_hotkey_id = obs.OBS_INVALID_HOTKEY_ID
listen_hotkey_id = obs.OBS_INVALID_HOTKEY_ID
listen_hotkey_pressed = False
ptt_release_event = threading.Event()
ptt_audio_lock = threading.Lock()
ptt_audio_chunks = []
last_speech_time = 0.0
last_periodic_request_time = time.time()
speech_restart_event = threading.Event()
manual_text_buffer = ""
available_models = []
models_lock = threading.Lock()

def log(message):
    try:
        obs.script_log(obs.LOG_INFO, "[VOICE AI] " + str(message))
    except Exception:
        print("[VOICE AI]", message)

def log_error(message):
    try:
        obs.script_log(obs.LOG_ERROR, "[VOICE AI ERROR] " + str(message))
    except Exception:
        print("[VOICE AI ERROR]", message)

def save_settings():
    try:
        with SETTINGS_SAVE_LOCK:
            os.makedirs(BASE_DIR, exist_ok=True)
            snapshot = {k: v for k, v in SETTINGS.items() if k not in EDITOR_ONLY_KEYS}
            temp_settings = SETTINGS_FILE + ".tmp"

            with open(temp_settings, "w", encoding="utf-8", newline="\n") as f:
                json.dump(snapshot, f, ensure_ascii=False, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_settings, SETTINGS_FILE)
    except Exception as e:
        log_error("Не удалось сохранить настройки: " + str(e))

def load_settings():
    global SETTINGS

    try:
        if not os.path.isfile(SETTINGS_FILE):
            log("Файл настроек ещё не создан")
            return

        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, dict):
            for key in SETTINGS:

                if key in data:

                    SETTINGS[key] = data[key]

            if "emotion_items_json" not in data:
                migrated_emotions = []
                for emotion_key, emotion_label in VALID_EMOTIONS:
                    migrated_emotions.append({
                        "key": emotion_key,
                        "label": emotion_label,
                        "path": str(data.get("emotion_" + emotion_key + "_path", "") or "")
                    })
                SETTINGS["emotion_items_json"] = json.dumps(migrated_emotions, ensure_ascii=False)

            legacy_defaults = {
                "threshold": (0.02, 0.035),
                "max_volume": (0.35, 0.20),
                "max_jump": (18.0, 55.0),
                "max_rotation": (8.0, 7.5),
                "attack": (0.08, 0),
                "release": (0.18, 140),
                "max_scale": (1.08, 1.04),
            }

            for key, (old_value, new_value) in legacy_defaults.items():
                try:
                    if key in data and abs(float(data[key]) - old_value) < 1e-6:
                        SETTINGS[key] = new_value
                except (TypeError, ValueError):
                    pass

        log("Настройки загружены")
    except Exception as e:
        log_error("Ошибка загрузки настроек: " + str(e))

def set_avatar_state(speaking=None, volume=None, jump=None, rotation=None, scale=None, emotion=None):
    with avatar_lock:
        if speaking is not None:
            avatar_state["speaking"] = bool(speaking)

        if volume is not None:
            avatar_state["volume"] = float(volume)

        if jump is not None:
            avatar_state["jump"] = float(jump)

        if rotation is not None:
            avatar_state["rotation"] = float(rotation)

        if scale is not None:
            avatar_state["scale"] = float(scale)

        if emotion is not None:
            avatar_state["emotion"] = str(emotion)

        avatar_state["avatar"] = str(SETTINGS.get("avatar_path", ""))
        avatar_state["emotion_paths"] = {item["key"]: item["path"] for item in get_emotion_items()}
        avatar_state["margin_left"] = int(SETTINGS.get("margin_left", 0))
        avatar_state["margin_right"] = int(SETTINGS.get("margin_right", 0))
        avatar_state["margin_top"] = int(SETTINGS.get("margin_top", 0))
        avatar_state["margin_bottom"] = int(SETTINGS.get("margin_bottom", 0))

def get_avatar_state():
    with avatar_lock:
        state = dict(avatar_state)

    state.update({
        "threshold": float(SETTINGS.get("threshold", 0.035)),
        "max_volume": float(SETTINGS.get("max_volume", 0.20)),
        "min_jump": float(SETTINGS.get("min_jump", 0.0)),
        "max_jump": float(SETTINGS.get("max_jump", 55.0)),
        "max_rotation": float(SETTINGS.get("max_rotation", 7.5)),
        "smoothing": float(SETTINGS.get("smoothing", 0.65)),
        "attack": float(SETTINGS.get("attack", 0)),
        "release": float(SETTINGS.get("release", 140)),
        "max_scale": float(SETTINGS.get("max_scale", 1.04)),
        "emotion_paths": {item["key"]: item["path"] for item in get_emotion_items()},
    })

    with obs_meter_lock:
        state["volume"] = float(obs_meter_volume)
        state["volume_db"] = float(obs_meter_db)

    return state

def _meter_audio_callback(param, magnitude, peak, input_peak):
    global obs_meter_volume, obs_meter_db

    try:
        best_db = -100.0
        for i in range(8):
            try:
                value = float(peak[i])
                if math.isfinite(value) and value > best_db:
                    best_db = value
            except Exception:
                break
            
        if best_db <= -100.0:
            linear = 0.0
        elif obs_db_to_mul_fn:
            linear = float(obs_db_to_mul_fn(ctypes.c_float(best_db)))
        else:
            linear = math.pow(10.0, best_db / 20.0)

        linear = max(0.0, min(1.0, linear))

        with obs_meter_lock:
            obs_meter_db = best_db
            obs_meter_volume = linear
    except Exception:
        pass

def detach_playback_meter():
    global obs_meter, obs_meter_source_name

    if obs_meter is None:
        return
    
    try:
        if obs_volmeter_remove_callback_fn and obs_meter_callback:
            obs_volmeter_remove_callback_fn(obs_meter, obs_meter_callback, None)
    except Exception:
        pass

    try:
        if obs_volmeter_detach_fn:
            obs_volmeter_detach_fn(obs_meter)
    except Exception:
        pass

    try:
        if obs_volmeter_destroy_fn:
            obs_volmeter_destroy_fn(obs_meter)
    except Exception:
        pass

    obs_meter = None
    obs_meter_source_name = ""

def attach_playback_meter():
    global obs_dll, obs_meter, obs_meter_callback, obs_meter_source_name
    global obs_get_source_by_name_fn, obs_source_release_fn
    global obs_volmeter_create_fn, obs_volmeter_destroy_fn
    global obs_volmeter_attach_fn, obs_volmeter_detach_fn
    global obs_volmeter_add_callback_fn, obs_volmeter_remove_callback_fn
    global obs_db_to_mul_fn

    selected = str(SETTINGS.get("source_name", "AI Voice")).strip()
    if obs_meter is not None and obs_meter_source_name == selected:
        return True
    detach_playback_meter()
    if not selected:
        return False
    try:
        if obs_dll is None:
            obs_dll = ctypes.WinDLL("obs.dll")
            obs_get_source_by_name_fn = obs_dll.obs_get_source_by_name
            obs_get_source_by_name_fn.argtypes = [ctypes.c_char_p]
            obs_get_source_by_name_fn.restype = ctypes.c_void_p
            obs_source_release_fn = obs_dll.obs_source_release
            obs_source_release_fn.argtypes = [ctypes.c_void_p]
            obs_source_release_fn.restype = None
            obs_volmeter_create_fn = obs_dll.obs_volmeter_create
            obs_volmeter_create_fn.argtypes = [ctypes.c_int]
            obs_volmeter_create_fn.restype = ctypes.c_void_p
            obs_volmeter_destroy_fn = obs_dll.obs_volmeter_destroy
            obs_volmeter_destroy_fn.argtypes = [ctypes.c_void_p]
            obs_volmeter_destroy_fn.restype = None
            obs_volmeter_attach_fn = obs_dll.obs_volmeter_attach_source
            obs_volmeter_attach_fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            obs_volmeter_attach_fn.restype = ctypes.c_bool
            obs_volmeter_detach_fn = obs_dll.obs_volmeter_detach_source
            obs_volmeter_detach_fn.argtypes = [ctypes.c_void_p]
            obs_volmeter_detach_fn.restype = None
            callback_type = ctypes.CFUNCTYPE(
                None, ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_float),
                ctypes.POINTER(ctypes.c_float),
                ctypes.POINTER(ctypes.c_float)
            )
            obs_meter_callback = callback_type(_meter_audio_callback)
            obs_volmeter_add_callback_fn = obs_dll.obs_volmeter_add_callback
            obs_volmeter_add_callback_fn.argtypes = [ctypes.c_void_p, callback_type, ctypes.c_void_p]
            obs_volmeter_add_callback_fn.restype = None
            obs_volmeter_remove_callback_fn = obs_dll.obs_volmeter_remove_callback
            obs_volmeter_remove_callback_fn.argtypes = [ctypes.c_void_p, callback_type, ctypes.c_void_p]
            obs_volmeter_remove_callback_fn.restype = None
            obs_db_to_mul_fn = obs_dll.obs_db_to_mul
            obs_db_to_mul_fn.argtypes = [ctypes.c_float]
            obs_db_to_mul_fn.restype = ctypes.c_float

        source = obs_get_source_by_name_fn(selected.encode("utf-8"))
        if not source:
            available = []
            try:
                sources = obs.obs_enum_sources()
                if sources:
                    try:
                        for item in sources:
                            try:
                                name = obs.obs_source_get_name(item)
                                if name:
                                    available.append(str(name))
                            except Exception:
                                pass
                    finally:
                        obs.source_list_release(sources)
            except Exception:
                pass

            names = ", ".join(available) if available else "список источников недоступен"

            log_error(
                "Источник для измерения громкости не найден: '" + selected +
                "'. Источники, видимые OBS: " + names +
                ". Выберите существующий источник в поле 'Источник аудио OBS'."
            )

            return False
        try:
            obs_meter = obs_volmeter_create_fn(2)
            if not obs_meter:
                log_error("obs_volmeter_create вернул NULL")
                return False
            
            obs_volmeter_add_callback_fn(obs_meter, obs_meter_callback, None)

            if not obs_volmeter_attach_fn(obs_meter, source):
                log_error("Не удалось подключить измеритель к источнику: " + selected)
                detach_playback_meter()
                return False
            
            obs_meter_source_name = selected
            log("Громкость аватара берётся с источника воспроизведения: " + selected)
            return True
        finally:
            obs_source_release_fn(source)
    except Exception as e:
        log_error("Ошибка подключения измерителя громкости: " + str(e))
        detach_playback_meter()
        return False

async def ws_send_state():
    if not ws_clients:
        return

    state = get_avatar_state()
    message = json.dumps(state, ensure_ascii=False)
    dead = []

    for client in list(ws_clients):
        try:
            await client.send(message)
        except Exception:
            dead.append(client)

    for client in dead:
        try:
            ws_clients.remove(client)
        except Exception:
            pass

async def ws_handler(websocket):
    ws_clients.add(websocket)

    log("Avatar WebSocket подключён")

    try:
        await websocket.send(json.dumps(get_avatar_state(), ensure_ascii=False))

        async for _ in websocket:
            pass

    except Exception:
        pass
    finally:
        try:
            ws_clients.remove(websocket)
        except Exception:
            pass

        log("Avatar WebSocket отключён")

async def ws_loop_main():
    global ws_server

    if websockets is None:
        log_error("Модуль websockets не установлен")

        return

    port = int(SETTINGS.get("ws_port", 8764))

    try:

        ws_server = await websockets.serve(ws_handler, "127.0.0.1", port)

        log(f"WebSocket запущен: 127.0.0.1:{port}")

        while not websocket_stop_event.is_set():
            await ws_send_state()

            interval = float(SETTINGS.get("send_interval", 33)) / 1000.0

            await asyncio.sleep(max(0.005, interval))
    except Exception as e:
        log_error("WebSocket ошибка: " + str(e))
    finally:
        try:
            if ws_server:
                ws_server.close()
                await ws_server.wait_closed()

        except Exception:
            pass

        for client in list(ws_clients):
            try:
                await client.close(code=1001, reason="OBS script unloading")
            except Exception:
                pass

        ws_clients.clear()

        ws_server = None

        log("WebSocket worker остановлен; порт освобождён")

def ws_worker():
    global ws_loop

    try:
        ws_loop = asyncio.new_event_loop()

        asyncio.set_event_loop(ws_loop)
        ws_loop.run_until_complete(ws_loop_main())
    except Exception as e:
        log_error("WebSocket worker ERROR: " + str(e))
    finally:
        try:
            ws_loop.close()
        except Exception:
            pass

        ws_loop = None

def start_websocket():
    global ws_thread

    if ws_thread and ws_thread.is_alive():
        return

    websocket_stop_event.clear()
    ws_thread = threading.Thread(target=ws_worker, daemon=True, name="VoiceAvatarWebSocket")
    ws_thread.start()

def get_microphones():

    devices = []

    if sd is None:
        return devices

    try:
        all_devices = sd.query_devices()

        for index, device in enumerate(all_devices):
            if device.get("max_input_channels", 0) > 0:
                name = device.get("name", f"Device {index}")

                devices.append((index, name))
    except Exception as e:
        log_error("Ошибка получения микрофонов: " + str(e))

    return devices

def get_microphone_index():
    selected = str(SETTINGS.get("microphone", "")).strip()
    devices = get_microphones()

    if not devices:
        return None

    if selected:
        try:
            index = int(selected)

            for (device_index, _) in devices:
                if device_index == index:
                    return index

        except Exception:
            pass

        selected_lower = selected.lower()

        for (index, name) in devices:
            if name.lower() == selected_lower:
                return index

    return devices[0][0]

def rate_supported(device_index, sample_rate):
    if sd is None:
        return False

    try:
        sd.check_input_settings(device=device_index, channels=1, samplerate=sample_rate, dtype="int16")

        return True
    except Exception:
        return False

def find_working_sample_rate(device_index):
    mode = SETTINGS.get("sample_rate_mode", "auto")

    if mode != "auto":
        try:
            rate = int(mode)

            if rate_supported(device_index, rate):
                return rate
        except Exception:
            pass

        log_error(f"Выбранная частота {mode} не поддерживается")

        return None

    candidates = [48000, 44100, 32000, 16000]

    try:
        device = sd.query_devices(device_index)
        default_rate = int(device.get("default_samplerate", 0))

        if default_rate in candidates:
            candidates.remove(default_rate)
            candidates.insert(0, default_rate)
    except Exception:
        pass

    for rate in candidates:
        if rate_supported(device_index, rate):
            return rate

    return None

def test_microphone():
    if sd is None:
        log_error("sounddevice не установлен")

        return

    device_index = get_microphone_index()

    if device_index is None:
        log_error("Микрофон не найден")

        return

    try:
        device = sd.query_devices(device_index)

        log("Микрофон: " + str(device.get("name")))

        supported = []

        for rate in [48000, 44100, 32000, 16000]:
            if rate_supported(device_index, rate):
                supported.append(rate)

        if supported:
            log("Поддерживаемые частоты: " + ", ".join(map(str, supported)))
        else:
            log_error("Нет подходящей частоты")
    except Exception as e:
        log_error("Ошибка теста микрофона: " + str(e))

def load_vosk():
    global vosk_model

    if Model is None:
        log_error("Vosk не установлен")

        return False

    if not os.path.isdir(VOSK_MODEL_PATH):
        log_error("Не найдена Vosk модель: " + VOSK_MODEL_PATH)

        return False

    try:
        if vosk_model is None:
            log("Загрузка русской Vosk модели...")

            vosk_model = Model(VOSK_MODEL_PATH)

            log("Русская Vosk модель загружена")

        return True
    except Exception as e:
        log_error("Ошибка загрузки Vosk: " + str(e))
        log_error(traceback.format_exc())

        return False

def microphone_callback(indata, frames, time_info, status):
    try:
        if status:
            pass
        chunk = bytes(indata)

        if SETTINGS.get("listen_by_hotkey", False) and listen_hotkey_pressed:
            with ptt_audio_lock:
                ptt_audio_chunks.append(chunk)
            return

        if not SETTINGS.get("listen_by_hotkey", False):
            speech_queue.put_nowait(chunk)
    except queue.Full:
        pass
    except Exception:
        pass

def pcm_to_wav_bytes(pcm_data, sample_rate):
    buffer = io.BytesIO()

    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(bytes(pcm_data))

    return buffer.getvalue()

def queue_audio_for_ai(pcm_data, sample_rate):
    if not pcm_data:
        return
    try:
        wav_data = pcm_to_wav_bytes(pcm_data, sample_rate)
        ai_queue.put_nowait(("audio", wav_data))
        log("Аудио записано и отправлено в очередь AI: %.1f сек" % (len(pcm_data) / 2 / sample_rate))
    except queue.Full:
        log_error("AI очередь заполнена — аудио не отправлено")
    except Exception as e:
        log_error("Не удалось подготовить аудио: " + str(e))

def speech_worker():
    global last_speech_time, ptt_audio_chunks
    if sd is None:
        log_error("sounddevice не установлен")
        return

    input_mode = str(SETTINGS.get("input_mode", "text") or "text")
    use_vosk = input_mode != "audio"

    if use_vosk and not load_vosk():
        return

    device_index = get_microphone_index()

    if device_index is None:
        log_error("Микрофон не найден")
        return
    try:
        device = sd.query_devices(device_index)
        log("Микрофон: " + str(device.get("name")))
    except Exception:
        pass

    sample_rate = find_working_sample_rate(device_index)
    if sample_rate is None:
        log_error("Не удалось подобрать частоту микрофона")
        return
    
    log("Микрофон sample rate: %s; режим: %s" % (sample_rate, input_mode))

    recognizer = None
    if use_vosk:
        recognizer = KaldiRecognizer(vosk_model, sample_rate)
        recognizer.SetWords(False)

    audio_buffer = bytearray()
    silence_seconds = 0.0
    voiced_seconds = 0.0
    last_chunk_time = time.time()
    silence_limit = 0.75
    min_audio_seconds = 0.35
    max_audio_seconds = 15.0
    rms_threshold = int(SETTINGS.get("audio_vad_threshold", 450) or 450)

    try:
        with sd.RawInputStream(samplerate=sample_rate, blocksize=8000, device=device_index, dtype="int16", channels=1, callback=microphone_callback):
            log("Захват микрофона запущен")
            while not stop_event.is_set():
                if SETTINGS.get("listen_by_hotkey", False):
                    if not ptt_release_event.wait(timeout=0.1):
                        continue
                    ptt_release_event.clear()
                    with ptt_audio_lock:
                        captured_chunks = list(ptt_audio_chunks)
                        ptt_audio_chunks = []
                    if not captured_chunks:
                        log("Push-to-talk: звук не захвачен")
                        continue
                    raw_audio = b"".join(captured_chunks)
                    if not use_vosk:
                        queue_audio_for_ai(raw_audio, sample_rate)
                        continue
                    try:
                        ptt_recognizer = KaldiRecognizer(vosk_model, sample_rate)
                        ptt_recognizer.SetWords(False)
                        recognized_parts = []

                        for captured_chunk in captured_chunks:
                            if ptt_recognizer.AcceptWaveform(captured_chunk):
                                part = json.loads(ptt_recognizer.Result()).get("text", "")
                                if part:
                                    recognized_parts.append(str(part))
                        final_part = json.loads(ptt_recognizer.FinalResult()).get("text", "")

                        if final_part:
                            recognized_parts.append(str(final_part))
                        text = " ".join(recognized_parts).strip()
                    except Exception as e:
                        log_error("Ошибка обработки Push-to-talk через Vosk: " + str(e))
                        continue
                    if text:
                        process_recognized_text(text)
                    continue

                try:
                    data = speech_queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                if not data:
                    continue

                if not use_vosk:
                    try:
                        rms = audioop.rms(data, 2) if len(data) >= 2 else 0
                    except Exception:
                        rms = 0
                    elapsed = max(0.01, len(data) / 2.0 / sample_rate)
                    last_chunk_time = time.time()

                    if rms >= rms_threshold:
                        audio_buffer.extend(data)
                        voiced_seconds += elapsed
                        silence_seconds = 0.0
                    elif audio_buffer:
                        audio_buffer.extend(data)
                        silence_seconds += elapsed

                    if audio_buffer and ((silence_seconds >= silence_limit and voiced_seconds >= min_audio_seconds) or len(audio_buffer) / 2 / sample_rate >= max_audio_seconds):
                        queue_audio_for_ai(bytes(audio_buffer), sample_rate)
                        audio_buffer.clear()
                        silence_seconds = 0.0
                        voiced_seconds = 0.0
                    continue

                try:
                    accepted = recognizer.AcceptWaveform(data)
                except Exception as e:
                    log_error("Vosk ошибка: " + str(e))
                    continue

                if not accepted:
                    continue

                try:
                    text = str(json.loads(recognizer.Result()).get("text", "")).strip()
                except Exception:
                    continue

                if text:
                    process_recognized_text(text)
    except Exception:
        log_error("Критическая ошибка микрофона:\n" + traceback.format_exc())

def process_recognized_text(text):
    global last_speech_time
    text = str(text or "").strip()

    if not text:
        return
    
    minimum_length = int(SETTINGS.get("min_text_length", 2))

    if len(text) < minimum_length:
        return
    
    normalized_text = re.sub(r"[^\w\s]", " ", text.lower())
    normalized_text = re.sub(r"\s+", " ", normalized_text).strip()
    stop_words = [
        re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", w.lower())).strip()
        for w in str(SETTINGS.get("stop_words", "")).splitlines() if w.strip()
    ]

    if any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", normalized_text) for w in stop_words if w):
        log("Стоп-фраза распознана — останавливаю озвучку")
        stop_event_voice.set()
        speech_restart_event.set()
        return
    
    now = time.time()
    cooldown = float(SETTINGS.get("speech_cooldown", 0.8))

    if now - last_speech_time < cooldown:
        return
    
    last_speech_time = now
    log("Распознано Vosk: " + text)

    try:
        ai_queue.put_nowait(text)
    except queue.Full:
        log_error("AI очередь заполнена")

def clean_ai_response(text):
    if not text:
        return ""

    text = str(text)
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<think>.*$", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"</?analysis>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"</?reasoning>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*assistant\s*:\s*", "", text, flags=re.IGNORECASE)
    text = text.replace("```", "")
    text = re.sub(r"\s+", " ", text)

    return text.strip()

def get_api_base_url():
    return str(SETTINGS.get("relay_base_url", "https://api.tokenmix.ai/v1") or "").strip().rstrip("/")

def fetch_api_models(log_errors=True):
    api_key = str(SETTINGS.get("relay_api_key", "") or "").strip()
    base_url = get_api_base_url()

    if not api_key:
        if log_errors:
            log_error("Укажи API Key перед загрузкой моделей")
        return []
    
    if not base_url.startswith(("https://", "http://")):
        if log_errors:
            log_error("URL API должен начинаться с https:// или http://")
        return []
    
    request = urllib.request.Request(
        base_url + "/models",
        headers={
            "Authorization": "Bearer " + api_key,
            "Accept": "application/json",
            "User-Agent": "OBS-Voice-Agent/1.0"
        },
        method="GET"
    )

    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))
        raw_models = result.get("data", []) if isinstance(result, dict) else []
        model_ids = []
        for item in raw_models:
            if isinstance(item, dict):
                model_id = str(item.get("id", "") or "").strip()
                if model_id and model_id not in model_ids:
                    model_ids.append(model_id)
        model_ids.sort(key=str.lower)
        with models_lock:
            available_models[:] = model_ids

        log("Список моделей обновлён: " + str(len(model_ids)))
        return model_ids
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            body = ""
        if log_errors:
            log_error("Ошибка загрузки моделей HTTP " + str(e.code) + ": " + body)
    except Exception as e:
        if log_errors:
            log_error("Ошибка загрузки моделей: " + str(e))
    return []

def api_fields_modified(props, prop, settings):
    try:
        SETTINGS["relay_base_url"] = obs.obs_data_get_string(settings, "relay_base_url").strip()
        SETTINGS["relay_api_key"] = obs.obs_data_get_string(settings, "relay_api_key").strip()
        save_settings()
    except Exception as e:
        log_error("Не удалось сохранить настройки API: " + str(e))
    return True

def refresh_models_button(props, prop):
    models = fetch_api_models()
    model_prop = obs.obs_properties_get(props, "relay_model")

    if model_prop is None:
        return True
    
    try:
        obs.obs_property_list_clear(model_prop)
        current_model = str(SETTINGS.get("relay_model", DEFAULT_RELAY_MODEL) or DEFAULT_RELAY_MODEL)
        if models:
            for model_id in models:
                obs.obs_property_list_add_string(model_prop, model_id, model_id)

        if current_model != "__custom__" and (not models or current_model not in models):
            obs.obs_property_list_add_string(model_prop, current_model, current_model)

        obs.obs_property_list_add_string(model_prop, "✏️ Ввести свою модель…", "__custom__")
    except Exception as e:
        log_error("Не удалось обновить выпадающий список моделей: " + str(e))

    return True

def model_choice_modified(props, prop, settings):
    try:
        model_value = obs.obs_data_get_string(settings, "relay_model")
        custom_prop = obs.obs_properties_get(props, "custom_model")
        if custom_prop is not None:
            obs.obs_property_set_visible(custom_prop, model_value == "__custom__")

        SETTINGS["relay_model"] = model_value

        try:
            SETTINGS["custom_model"] = obs.obs_data_get_string(settings, "custom_model").strip()
        except Exception:
            pass

        save_settings()
    except Exception as e:
        log_error("Не удалось сохранить выбранную модель: " + str(e))

    return True

def custom_model_modified(props, prop, settings):
    try:
        SETTINGS["custom_model"] = obs.obs_data_get_string(settings, "custom_model").strip()
        save_settings()
    except Exception as e:
        log_error("Не удалось сохранить ID своей модели: " + str(e))

    return True

def input_mode_modified(props, prop, settings):
    try:
        mode = obs.obs_data_get_string(settings, "input_mode") or "text"
        SETTINGS["input_mode"] = mode
        
        save_settings()
    except Exception:
        pass

    return True

def manual_text_modified(props, prop, settings):
    global manual_text_buffer

    try:
        manual_text_buffer = obs.obs_data_get_string(settings, "manual_text")
        SETTINGS["manual_text"] = manual_text_buffer
    except Exception:
        pass

    return True

def send_manual_text_button(props, prop):
    global manual_text_buffer
    message = str(manual_text_buffer or "").strip()

    if not message:
        log_error("Сначала введи текст сообщения")
        return True
    
    try:
        ai_queue.put_nowait(message)
        manual_text_buffer = ""
        SETTINGS["manual_text"] = ""
        save_settings()
        log("Текст отправлен в AI: " + message)
    except queue.Full:
        log_error("AI очередь заполнена — сообщение не отправлено")
    return True

def relay_request(user_text):
    api_key = str(SETTINGS.get("relay_api_key", "")).strip()
    model_choice = str(SETTINGS.get("relay_model", DEFAULT_RELAY_MODEL) or DEFAULT_RELAY_MODEL).strip()
    model = (str(SETTINGS.get("custom_model", "") or "").strip() if model_choice == "__custom__" else model_choice)

    if not api_key:
        log_error("RelayModels API key не задан")

        return ""

    if not model:
        log_error("RelayModels model не задан")

        return ""

    base_url = get_api_base_url()
    if not base_url:
        log_error("URL AI API не задан")
        return ""
    
    if not base_url.startswith(("https://", "http://")):
        log_error("URL AI API должен начинаться с https:// или http://")
        return ""
    
    url = base_url + "/chat/completions"

    system_prompt = str(SETTINGS.get("system_prompt", "") or "").strip()
    system_prompt += (
        "Каждый ответ ОБЯЗАТЕЛЬНО начинай строго с тега настроения в квадратных скобках, "
        "затем один пробел и сам текст ответа: [настроение] сообщение. "
        f"Допустимые настроения (ключи и названия): {[(x['key'], x['label']) for x in get_emotion_items()]} "
        "Выбирай одно настроение, которое лучше всего передаёт тон ответа. "
        "Пример формата: [happy] Вот это действительно хорошая новость! "
        "В озвучиваемом сообщении не повторяй тег настроения. "
    )

    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": system_prompt
            },
            {
                "role": "user",
                "content": user_text
            }
        ],
        "temperature": 0.8,
        "max_tokens": 200,
        "stream": False,
    }

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key, "User-Agent": "OBS-Voice-Agent/1.0"}, method="POST")

    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            raw = response.read()

        result = json.loads(raw.decode("utf-8"))
        choices = result.get("choices", [])

        if not choices:
            log_error("RelayModels вернул пустой choices")

            return ""

        message = choices[0].get("message", {})
        content = message.get("content", "")

        if content is None:
            return ""

        content = clean_ai_response(content)

        return content
    except urllib.error.HTTPError as e:
        try:
            error_body = e.read().decode("utf-8", errors="replace")
        except Exception:
            error_body = ""

        log_error(f"AI API HTTP {e.code}: {error_body}")

        return ""

    except urllib.error.URLError as e:
        log_error("RelayModels connection error: " + str(e))

        return ""
    except Exception as e:
        log_error("RelayModels ERROR: " + str(e))
        log_error(traceback.format_exc())

        return ""

def parse_ai_emotion_response(text):
    text = str(text or "").strip()
    match = re.match(r"^\s*\[([^]]{1,32})\]\s*", text, flags=re.IGNORECASE)
    emotion = "neutral"

    if match:
        raw_emotion = match.group(1).strip().lower()
        valid_keys = {item["key"] for item in get_emotion_items()}

        emotion = raw_emotion if raw_emotion in valid_keys else "neutral"
        text = text[match.end():].strip()
    else:
        log("AI-ответ без тега настроения; используется neutral")

    text = re.sub(r"[\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0000FE0F\U0000200D]", "", text)
    text = re.sub(r"(?<!\w)(?:[:;=8][-^']?[)(/\\DPp]|[)(/\\DPp][-^']?[:;=8])(?!\w)", "",  text)
    text = re.sub(r"\s+", " ", text).strip()

    return emotion, text

def relay_request_audio(wav_data):
    api_key = str(SETTINGS.get("relay_api_key", "") or "").strip()
    model_choice = str(SETTINGS.get("relay_model", DEFAULT_RELAY_MODEL) or DEFAULT_RELAY_MODEL).strip()
    model = str(SETTINGS.get("custom_model", "") or "").strip() if model_choice == "__custom__" else model_choice
    base_url = get_api_base_url()

    if not api_key or not model or not base_url.startswith(("https://", "http://")):
        log_error("Для отправки аудио проверь URL API, API Key и модель")
        return ""
    
    system_prompt = str(SETTINGS.get("system_prompt", "") or "").strip()
    system_prompt += (
        "Каждый ответ ОБЯЗАТЕЛЬНО начинай строго с тега настроения в квадратных скобках, "
        "затем один пробел и сам текст ответа: [настроение] сообщение. "
        f"Допустимые настроения (ключи и названия): {[(x['key'], x['label']) for x in get_emotion_items()]} "
        "Выбирай одно настроение, которое лучше всего передаёт тон ответа. "
        "Пример формата: [happy] Вот это действительно хорошая новость! "
        "В озвучиваемом сообщении не повторяй тег настроения. "
    )
    encoded_audio = base64.b64encode(wav_data).decode("ascii")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": [
                {"type": "input_audio", "input_audio": {"data": encoded_audio, "format": "wav"}}
            ]}
        ],
        "temperature": 0.8,
        "max_tokens": 200,
        "stream": False
    }
    request = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key,
                 "User-Agent": "OBS-Voice-Agent/1.0"},
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            result = json.loads(response.read().decode("utf-8", errors="replace"))
        choices = result.get("choices", [])

        if not choices:
            log_error("API не вернул choices для аудиозапроса: " + str(result)[:1000])
            return ""
        
        content = choices[0].get("message", {}).get("content", "")
        if isinstance(content, list):
            content = " ".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
        return str(content or "").strip()
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", errors="replace")
        except Exception:
            detail = str(e)
        log_error("API не принял аудио (HTTP %s). Возможно, выбранная модель или провайдер не поддерживает input_audio. %s" % (e.code, detail[:1500]))
    except Exception as e:
        log_error("Ошибка отправки аудио в API: " + str(e))

    return ""

def get_periodic_history(category):
    try:
        with periodic_history_lock:
            data = json.loads(SETTINGS.get("periodic_recent_responses_json", "{}"))
        value = data.get(category, []) if isinstance(data, dict) else []

        return [str(x) for x in value if str(x).strip()][-20:] if isinstance(value, list) else []
    except Exception:
        return []

def remember_periodic_response(category, response):
    if not category or not response:
        return
    
    try:
        with periodic_history_lock:
            data = json.loads(SETTINGS.get("periodic_recent_responses_json", "{}"))

            if not isinstance(data, dict):
                data = {}

            history = data.get(category, [])

            if not isinstance(history, list):
                history = []

            history.append(str(response).strip())
            data[category] = history[-20:]
            SETTINGS["periodic_recent_responses_json"] = json.dumps(data, ensure_ascii=False)
            save_settings()
    except Exception as exc:
        log_error("Не удалось сохранить историю периодических ответов: " + str(exc))

def ai_worker():
    log("AI worker запущен")

    while not stop_event.is_set():
        try:
            text = ai_queue.get(timeout=0.2)
        except queue.Empty:
            if SETTINGS.get("periodic_enabled", False):
                now = time.time()
                interval = max(1, int(SETTINGS.get("periodic_interval_minutes", 8) or 8)) * 60
                global last_periodic_request_time

                if now - last_periodic_request_time >= interval:
                    last_periodic_request_time = now
                    items = [x for x in get_periodic_items() if x.get("enabled", True) and int(x.get("chance", 0) or 0) > 0]
                    total = sum(max(0, int(x.get("chance", 0) or 0)) for x in items)

                    if items and total > 0:
                        pick = random.uniform(0, total)
                        chosen = items[-1]

                        for item in items:
                            pick -= max(0, int(item.get("chance", 0) or 0))
                            if pick <= 0:
                                chosen = item
                                break

                        try:
                            ai_queue.put_nowait("[Периодическая тема: " + str(chosen.get("name", "Запрос")) + "] " + str(chosen.get("prompt", "")))
                            log("Запущен периодический запрос: " + str(chosen.get("name", "Запрос")))
                        except queue.Full:
                            log("Периодический запрос пропущен: очередь AI заполнена")
            continue

        if not text:
            continue

        try:
            periodic_category = ""

            if isinstance(text, tuple) and len(text) == 2 and text[0] == "audio":
                log("Отправка аудио в AI API (%d байт WAV)" % len(text[1]))
                response = relay_request_audio(text[1])
            else:
                request_text = str(text)
                periodic_match = re.match(r"^\[Периодическая тема:\s*(.*?)\]\s*(.*)$", request_text, flags=re.DOTALL)
                if periodic_match:
                    periodic_category = periodic_match.group(1).strip()
                    request_text = periodic_match.group(2).strip()
                    previous = get_periodic_history(periodic_category)
                    if previous:
                        request_text += "\n\nНе повторяй и не пересказывай эти недавние ответы этой категории; придумай другой вариант:\n- " + "\n- ".join(previous)
                log("Запрос к RelayModels: " + request_text)
                response = relay_request(request_text)

            if not response:
                continue

            response = clean_ai_response(response)

            emotion, response = parse_ai_emotion_response(response)
            set_avatar_state(emotion=emotion)

            if periodic_category and response:
                remember_periodic_response(periodic_category, response)

            if not response:
                set_avatar_state(emotion="neutral")
                continue

            log("AI ответ: " + f"[{emotion}] {response}")

            try:
                generate_voice(response)
            finally:
                set_avatar_state(speaking=False, volume=0.0, jump=0.0, rotation=0.0, scale=1.0, emotion="neutral")
        except Exception as e:
            set_avatar_state(emotion="neutral")
            log_error("AI worker ERROR: " + str(e))
            log_error(traceback.format_exc())

def load_piper():
    global piper_voice

    if PiperVoice is None:
        log_error("Библиотека piper не установлена")

        return False

    if not os.path.isfile(PIPER_MODEL):
        log_error("Не найдена Piper модель: " + PIPER_MODEL)

        return False

    if piper_voice is not None:
        return True

    try:
        log("Загрузка Piper модели...")

        piper_voice = PiperVoice.load(PIPER_MODEL)

        log("Piper модель загружена")

        return True
    except Exception as e:
        log_error("Ошибка загрузки Piper: " + str(e))
        log_error(traceback.format_exc())

        piper_voice = None

        return False

def run_piper(text):
    global piper_voice

    if not load_piper():
        return False

    try:
        if os.path.exists(TEMP_VOICE_FILE):
            try:
                os.remove(TEMP_VOICE_FILE)
            except Exception:
                pass

        log("Piper: синтез текста...")

        with wave.open(TEMP_VOICE_FILE, "wb") as wav_file:
            piper_voice.synthesize_wav(text, wav_file)

        if not os.path.isfile(TEMP_VOICE_FILE):
            log_error("Piper не создал WAV")

            return False

        size = os.path.getsize(TEMP_VOICE_FILE)

        if size <= 44:
            log_error(f"Piper создал пустой WAV: {size} bytes")

            return False

        with wave.open(TEMP_VOICE_FILE, "rb") as wf:
            channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            sample_rate = wf.getframerate()
            frames = wf.getnframes()

        if frames <= 0:
            log_error(f"Piper WAV не содержит аудио: {size} bytes, {frames} frames")

            return False

        duration = frames / float(sample_rate)

        log(f"Piper WAV готов: {size} bytes | {sample_rate} Hz | {channels} ch | {sample_width * 8} bit | {duration:.2f} sec")

        return True

    except Exception as e:
        log_error("Ошибка Piper: " + str(e))
        log_error(traceback.format_exc())

        return False

def get_wav_volume(path):
    try:
        with wave.open(path, "rb") as wf:
            channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())

        if not frames:
            return 0.0

        if channels > 1:
            frames = audioop.tomono(frames, sample_width, 0.5, 0.5)

        rms = audioop.rms(frames, sample_width)
        max_value = float(2 ** (8 * sample_width - 1))
        value = (rms / max_value)

        return max(0.0, min(1.0, value))
    except Exception:
        return 0.0

def get_wav_duration(path):
    try:
        with wave.open(path, "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()

            if rate <= 0:
                return 0.0

            return (frames / float(rate))
    except Exception:
        return 1.0

def stop_obs_voice():
    try:
        source_name = SETTINGS.get("source_name", "AI Voice")
        source = obs.obs_get_source_by_name(source_name)

        if source is None:
            log(f"OBS источник '{source_name}' не найден")

            return

        try:
            try:
                obs.obs_source_media_stop(source)
            except Exception:
                pass

            source_settings = (obs.obs_source_get_settings(source))

            try:
                obs.obs_data_set_string( source_settings, "local_file", "")
                obs.obs_source_update(source, source_settings)
            finally:
                obs.obs_data_release(source_settings)

            log("[AI VOICE] Старый voice.wav остановлен и отвязан")
        finally:
            obs.obs_source_release(source)
    except Exception as e:
        log_error("Ошибка остановки OBS Voice: " + str(e))

def start_obs_voice():
    try:
        source_name = SETTINGS.get("source_name", "AI Voice")
        source = obs.obs_get_source_by_name(source_name)

        if source is None:
            log_error(f"OBS источник '{source_name}' не найден")

            return False

        try:
            try:
                obs.obs_source_media_stop(source)
            except Exception:
                pass

            source_settings = (obs.obs_source_get_settings(source))

            try:
                obs.obs_data_set_string(source_settings, "local_file", VOICE_FILE)
                obs.obs_source_update(source,source_settings)
            finally:
                obs.obs_data_release(source_settings)

            time.sleep(0.10)

            obs.obs_source_media_restart(source)

            log("[AI VOICE] Новый voice.wav запущен")

            return True
        finally:
            obs.obs_source_release(source)
    except Exception as e:
        log_error("Ошибка запуска OBS Voice: " + str(e))

        return False

def replace_voice_file():
    try:

        if not os.path.isfile(TEMP_VOICE_FILE):
            log_error("Временный WAV не найден")

            return False

        stable = False

        for _ in range(30):
            try:
                size1 = os.path.getsize(TEMP_VOICE_FILE)
            except Exception:
                time.sleep(0.03)

                continue

            time.sleep(0.03)

            try:
                size2 = os.path.getsize(TEMP_VOICE_FILE)
            except Exception:
                continue

            if (size1 == size2 and size1 > 44):
                stable = True

                break

        if not stable:
            log_error("Временный WAV ещё изменяется")

            return False

        stop_obs_voice()

        time.sleep(0.10)

        os.replace(TEMP_VOICE_FILE, VOICE_FILE)

        if not os.path.isfile(VOICE_FILE):
            log_error("voice.wav не появился после замены")

            return False

        size1 = os.path.getsize(VOICE_FILE)

        if size1 <= 44:
            log_error("voice.wav пустой")

            return False

        time.sleep(0.08)

        size2 = os.path.getsize(VOICE_FILE)

        if size1 != size2:
            log_error("voice.wav ещё изменяется")

            return False

        log(f"voice.wav полностью готов: {size1} bytes")

        return True
    except Exception as e:
        log_error("Ошибка замены voice.wav: " + str(e))

        return False

def generate_voice(text):

    text = clean_ai_response(text)

    if not text:
        return

    stop_event_voice.clear()

    log("Генерация голоса...")

    if not run_piper(text):
        return

    if not replace_voice_file():
        return

    duration = get_wav_duration(VOICE_FILE)

    if duration <= 0:
        return

    start_obs_voice()

    start_time = time.time()

    set_avatar_state(speaking=True, volume=0.0, jump=0.0, rotation=0.0, scale=1.0)

    while not stop_event.is_set() and not stop_event_voice.is_set():
        elapsed = (time.time() - start_time)

        if elapsed >= duration:
            break

        set_avatar_state(speaking=True)
        time.sleep(0.033)

    set_avatar_state(speaking=False, volume=0.0, jump=0.0, rotation=0.0, scale=1.0)

    stop_event_voice.clear()
    speech_restart_event.set()

def script_properties():
    props = obs.obs_properties_create()
    mic_group = (obs.obs_properties_create())

    obs.obs_properties_add_bool(mic_group, "speech_enabled", "Включить распознавание микрофона")
    obs.obs_properties_add_bool(mic_group, "listen_by_hotkey", "Только при удержании бинда (Push-to-talk)")

    mic_list = (obs.obs_properties_add_list(mic_group, "microphone", "Микрофон", obs.OBS_COMBO_TYPE_LIST, obs.OBS_COMBO_FORMAT_STRING))

    for index, name in get_microphones():
        obs.obs_property_list_add_string(mic_list, f"{name} [{index}]", str(index))

    rate_list = (obs.obs_properties_add_list(mic_group, "sample_rate_mode", "Частота микрофона", obs.OBS_COMBO_TYPE_LIST, obs.OBS_COMBO_FORMAT_STRING))

    obs.obs_property_list_add_string(rate_list, "Авто", "auto")

    for rate in [16000, 32000, 44100, 48000]:
        obs.obs_property_list_add_string(rate_list, str(rate), str(rate))

    obs.obs_properties_add_float_slider(mic_group, "speech_cooldown", "Задержка между фразами", 0.0, 5.0, 0.1)
    obs.obs_properties_add_int(mic_group, "min_text_length", "Минимальная длина фразы", 1, 100, 1)
    obs.obs_properties_add_text(mic_group, "stop_words", "Стоп-слова (каждое с новой строки)", obs.OBS_TEXT_MULTILINE)
    obs.obs_properties_add_button(mic_group, "refresh_microphones", "Обновить микрофоны", refresh_microphones)
    obs.obs_properties_add_button(mic_group, "test_microphone", "Проверить микрофон", test_microphone_button)
    obs.obs_properties_add_group(props, "microphone_group", "🎤 Микрофон и Vosk", obs.OBS_GROUP_NORMAL, mic_group)

    ai_group = obs.obs_properties_create()
    api_url_prop = obs.obs_properties_add_text(ai_group, "relay_base_url", "URL AI API (без /chat/completions)", obs.OBS_TEXT_DEFAULT)
    api_key_prop = obs.obs_properties_add_text(ai_group, "relay_api_key", "API Key", obs.OBS_TEXT_PASSWORD)

    obs.obs_property_set_modified_callback(api_url_prop, api_fields_modified)
    obs.obs_property_set_modified_callback(api_key_prop, api_fields_modified)

    model_list = obs.obs_properties_add_list(ai_group, "relay_model", "Модель", obs.OBS_COMBO_TYPE_LIST, obs.OBS_COMBO_FORMAT_STRING)
    current_model = str(SETTINGS.get("relay_model", DEFAULT_RELAY_MODEL) or DEFAULT_RELAY_MODEL)

    with models_lock:
        cached_models = list(available_models)

    if not cached_models and SETTINGS.get("relay_api_key"):
        cached_models = fetch_api_models(log_errors=False)

    for model_id in cached_models:
        obs.obs_property_list_add_string(model_list, model_id, model_id)

    if current_model != "__custom__" and (not cached_models or current_model not in cached_models):
        obs.obs_property_list_add_string(model_list, current_model, current_model)

    obs.obs_property_list_add_string(model_list, "✏️ Ввести свою модель…", "__custom__")
    obs.obs_property_set_modified_callback(model_list, model_choice_modified)

    custom_model_prop = obs.obs_properties_add_text(ai_group, "custom_model", "ID своей модели", obs.OBS_TEXT_DEFAULT)

    obs.obs_property_set_visible(custom_model_prop, current_model == "__custom__")
    obs.obs_property_set_modified_callback(custom_model_prop, custom_model_modified)
    obs.obs_properties_add_button(ai_group, "refresh_models", "Обновить список моделей", refresh_models_button)
    obs.obs_properties_add_text(ai_group, "system_prompt", "System Prompt", obs.OBS_TEXT_MULTILINE)
    obs.obs_properties_add_button(ai_group, "test_relay", "Проверить API", test_relay_button)
    obs.obs_properties_add_group(props, "ai_group", "🤖 AI / API", obs.OBS_GROUP_NORMAL, ai_group)

    input_group = obs.obs_properties_create()
    input_mode_prop = obs.obs_properties_add_list(input_group, "input_mode", "Способ ввода", obs.OBS_COMBO_TYPE_LIST, obs.OBS_COMBO_FORMAT_STRING)

    obs.obs_property_list_add_string(input_mode_prop, "Голос — отправлять аудио в AI API", "audio")
    obs.obs_property_list_add_string(input_mode_prop, "Текст — Vosk распознаёт речь, Piper озвучивает ответ", "text")

    if SETTINGS.get("input_mode") == "voice":
        SETTINGS["input_mode"] = "text"

    obs.obs_property_set_modified_callback(input_mode_prop, input_mode_modified)
    obs.obs_properties_add_text(
        input_group, "input_mode_info",
        "Режим audio отправляет записанный звук модели. Режим text распознаёт речь через Vosk, отправляет текст модели и озвучивает ответ через Piper.",
        obs.OBS_TEXT_INFO
    )
    obs.obs_properties_add_group(props, "input_group", "⌨️ Текст / 🎤 Голос", obs.OBS_GROUP_NORMAL, input_group)

    voice_group = (obs.obs_properties_create())

    source_list = obs.obs_properties_add_list(voice_group, "source_name", "Источник аудио OBS", obs.OBS_COMBO_TYPE_LIST, obs.OBS_COMBO_FORMAT_STRING)
    sources = obs.obs_enum_sources()
    if sources:
        try:
            for source in sources:
                try:
                    name = obs.obs_source_get_name(source)
                    if name:
                        obs.obs_property_list_add_string(source_list, name, name)
                except Exception:
                    pass
        finally:
            obs.source_list_release(sources)

    obs.obs_properties_add_group(props, "voice_group", "🔊 Голос / OBS", obs.OBS_GROUP_NORMAL, voice_group)

    global emotion_dropdown_property, periodic_dropdown_property

    emotion_group = obs.obs_properties_create()
    emotion_select = obs.obs_properties_add_list(emotion_group, "emotion_selected_key", "Выбрать существующую эмоцию", obs.OBS_COMBO_TYPE_LIST, obs.OBS_COMBO_FORMAT_STRING)
    emotion_dropdown_property = emotion_select

    for item in get_emotion_items():
        obs.obs_property_list_add_string(emotion_select, f"{item['label']} ({item['key']})", item["key"])

    p_select = obs.obs_properties_get(emotion_group, "emotion_selected_key")
    if p_select:
        obs.obs_property_set_modified_callback(p_select, emotion_select_modified)

    obs.obs_properties_add_text(emotion_group, "emotion_editor_key", "Ключ эмоции (латиницей, например happy)", obs.OBS_TEXT_DEFAULT)
    obs.obs_properties_add_text(emotion_group, "emotion_editor_label", "Название эмоции", obs.OBS_TEXT_DEFAULT)
    obs.obs_properties_add_path(emotion_group, "emotion_editor_path", "Изображение эмоции", obs.OBS_PATH_FILE, "Изображения (*.png *.jpg *.jpeg *.webp)", None)

    for name in ("emotion_editor_key", "emotion_editor_label", "emotion_editor_path"):
        p_edit = obs.obs_properties_get(emotion_group, name)
        if p_edit:
            obs.obs_property_set_modified_callback(p_edit, emotion_editor_modified)

    obs.obs_properties_add_button(emotion_group, "emotion_add_update", "➕ Добавить / сохранить эмоцию", add_or_update_emotion)
    obs.obs_properties_add_button(emotion_group, "emotion_delete", "🗑 Удалить выбранную эмоцию", delete_emotion)
    obs.obs_properties_add_text(emotion_group, "emotion_manager_info", "Выбери эмоцию сверху для редактирования. Список обновляется сразу после добавления или удаления. Черновик не сохраняется при вводе; нажми кнопку «Добавить / сохранить» для записи в JSON. Эмоцию neutral удалить нельзя.", obs.OBS_TEXT_INFO)
    obs.obs_properties_add_group(props, "emotion_manager_group", "🙂 Эмоции — управление", obs.OBS_GROUP_NORMAL, emotion_group)

    periodic_group = obs.obs_properties_create()

    obs.obs_properties_add_bool(periodic_group, "periodic_enabled", "Включить периодические запросы")
    obs.obs_properties_add_int(periodic_group, "periodic_interval_minutes", "Интервал между запросами (минуты)", 1, 1440, 1)

    periodic_select = obs.obs_properties_add_list(periodic_group, "periodic_selected_name", "Выбрать существующую категорию", obs.OBS_COMBO_TYPE_LIST, obs.OBS_COMBO_FORMAT_STRING)
    periodic_dropdown_property = periodic_select

    for item in get_periodic_items():
        item_name = str(item.get("name", ""))
        obs.obs_property_list_add_string(periodic_select, item_name, item_name)

    p_select = obs.obs_properties_get(periodic_group, "periodic_selected_name")
    if p_select:
        obs.obs_property_set_modified_callback(p_select, periodic_select_modified)

    obs.obs_properties_add_text(periodic_group, "periodic_editor_name", "Название категории (например, Факт)", obs.OBS_TEXT_DEFAULT)
    obs.obs_properties_add_text(periodic_group, "periodic_editor_prompt", "Промпт для AI", obs.OBS_TEXT_MULTILINE)
    obs.obs_properties_add_int_slider(periodic_group, "periodic_editor_chance", "Шанс выбора (%)", 0, 100, 1)
    obs.obs_properties_add_bool(periodic_group, "periodic_editor_enabled", "Категория включена")

    for name in ("periodic_editor_name", "periodic_editor_prompt", "periodic_editor_chance", "periodic_editor_enabled"):
        p_edit = obs.obs_properties_get(periodic_group, name)
        if p_edit:
            obs.obs_property_set_modified_callback(p_edit, periodic_editor_modified)

    obs.obs_properties_add_button(periodic_group, "periodic_add_update", "➕ Добавить / сохранить категорию", add_or_update_periodic_item)
    obs.obs_properties_add_button(periodic_group, "periodic_delete", "🗑 Удалить категорию по названию", delete_periodic_item)
    obs.obs_properties_add_text(periodic_group, "periodic_info", "Выбери категорию сверху для редактирования промпта и шанса. Список обновляется сразу после добавления или удаления. Черновик не сохраняется при вводе; нажми кнопку «Добавить / сохранить» для записи в JSON. Шансы — относительные веса: 40 / 35 / 25 дают примерно 40% / 35% / 25% при трёх включённых категориях.", obs.OBS_TEXT_INFO)
    obs.obs_properties_add_group(props, "periodic_group", "🔁 Периодические факты, шутки и темы", obs.OBS_GROUP_NORMAL, periodic_group)


    avatar_group = (obs.obs_properties_create())

    obs.obs_properties_add_path(avatar_group, "avatar_path", "Основное изображение (по умолчанию)", obs.OBS_PATH_FILE, "Изображения (*.png *.jpg *.jpeg *.webp)", None)
    obs.obs_properties_add_text(avatar_group, "emotion_paths_info", "Пути изображений настраиваются в разделе «Эмоции — управление». Пустой путь = основное изображение.", obs.OBS_TEXT_INFO)
    obs.obs_properties_add_float_slider(avatar_group, "threshold", "Порог громкости", 0.0, 1.0, 0.001)
    obs.obs_properties_add_float_slider(avatar_group, "max_volume", "Максимальная громкость", 0.001, 1.0, 0.001)
    obs.obs_properties_add_float_slider(avatar_group, "min_jump", "Минимальный прыжок", 0.0, 500.0, 1.0)
    obs.obs_properties_add_float_slider(avatar_group, "max_jump", "Максимальный прыжок", 0.0, 1000.0, 1.0)
    obs.obs_properties_add_float_slider(avatar_group, "max_rotation", "Максимальный наклон", 0.0, 45.0, 0.1)
    obs.obs_properties_add_float_slider(avatar_group, "smoothing", "Сглаживание", 0.0, 0.99, 0.01)
    obs.obs_properties_add_int_slider(avatar_group,"attack", "Attack (мс)", 0, 1000, 1)
    obs.obs_properties_add_int_slider(avatar_group, "release", "Release (мс)", 0, 2000, 1)
    obs.obs_properties_add_float_slider(avatar_group, "max_scale", "Максимальный масштаб", 1.0, 2.0, 0.01)
    obs.obs_properties_add_group(props, "avatar_group", "🖼 Аватар", obs.OBS_GROUP_NORMAL, avatar_group)

    margin_group = (obs.obs_properties_create())

    obs.obs_properties_add_int(margin_group, "margin_left", "Слева", 0, 2000, 1)
    obs.obs_properties_add_int(margin_group, "margin_right", "Справа", 0, 2000, 1)
    obs.obs_properties_add_int(margin_group, "margin_top", "Сверху", 0, 2000, 1)
    obs.obs_properties_add_int(margin_group, "margin_bottom", "Снизу", 0, 2000, 1)
    obs.obs_properties_add_group(props, "margin_group", "📐 Отступы аватара", obs.OBS_GROUP_NORMAL, margin_group)

    ws_group = (obs.obs_properties_create())

    obs.obs_properties_add_int(ws_group, "ws_port", "WebSocket порт", 1, 65535, 1)
    obs.obs_properties_add_int(ws_group, "send_interval", "Интервал отправки (мс)", 8, 100, 1)
    obs.obs_properties_add_group(props, "ws_group", "🌐 WebSocket / Avatar HTML", obs.OBS_GROUP_NORMAL, ws_group)

    return props

def refresh_microphones(props, prop):
    log("Список микрофонов обновлён")
    return True

def test_microphone_button(props, prop):
    test_microphone()
    return True

def test_relay_button(props, prop):
    api_key = str(SETTINGS.get("relay_api_key", "")).strip()

    if not api_key:
        log_error("Сначала укажи API Key")
        return True

    try:
        url = get_api_base_url() + "/models"
        request = urllib.request.Request(
            url,
            headers={
                "Authorization": "Bearer " + api_key,
                "User-Agent": "OBS-Voice-Agent/1.0"
            }
        )

        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))

        models = data.get("data", [])

        model_ids = [str(item.get("id", "")).strip() for item in models if isinstance(item, dict) and item.get("id")]
        with models_lock:
            available_models[:] = sorted(set(model_ids), key=str.lower)

        log(f"AI API подключён. Моделей: {len(models)}")

        for model in models[:20]:
            if isinstance(model, dict):
                model_id = model.get("id", "")

                if model_id:
                    log("Model: " + str(model_id))
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            body = ""
        log_error(f"AI API HTTP {e.code}: {body}")
    except Exception as e:
        log_error("AI API test ERROR: " + str(e))

    return True

def script_update(settings):
    global SETTINGS, listen_hotkey_pressed

    old_snapshot = {
        key: SETTINGS.get(key)
        for key in SETTINGS
        if key not in UI_ONLY_KEYS
    }
    old_enabled = SETTINGS.get("speech_enabled", True)
    old_microphone = SETTINGS.get("microphone", "")
    old_rate = SETTINGS.get("sample_rate_mode", "auto")
    old_input_mode = SETTINGS.get("input_mode", "text")

    changed_keys = set()
    for key in list(SETTINGS):
        if key in UI_ONLY_KEYS:
            continue
        try:
            default_value = DEFAULT_SETTINGS.get(key, SETTINGS[key])
            if isinstance(default_value, bool):
                value = obs.obs_data_get_bool(settings, key)
            elif isinstance(default_value, int):
                value = obs.obs_data_get_int(settings, key)
            elif isinstance(default_value, float):
                value = obs.obs_data_get_double(settings, key)
            else:
                value = obs.obs_data_get_string(settings, key)
            if SETTINGS.get(key) != value:
                changed_keys.add(key)
                SETTINGS[key] = value
        except Exception:
            pass

    if changed_keys:
        save_settings()

    meter_keys = {"source_name", "meter_source_name"}
    if changed_keys & meter_keys:
        try:
            attach_playback_meter()
        except Exception as e:
            log_error("Не удалось обновить источник измерителя: " + str(e))

    new_enabled = SETTINGS.get("speech_enabled", True)
    new_microphone = SETTINGS.get("microphone", "")
    new_rate = SETTINGS.get("sample_rate_mode", "auto")
    new_input_mode = SETTINGS.get("input_mode", "text")
    microphone_changed = (
        old_enabled != new_enabled
        or old_microphone != new_microphone
        or old_rate != new_rate
        or old_input_mode != new_input_mode
    )

    if microphone_changed:
        listen_hotkey_pressed = False

        ptt_release_event.clear()
        with ptt_audio_lock:
            ptt_audio_chunks.clear()

        if worker_started:
            log("Изменились настройки микрофона — перезапускаю обработчик")
            restart_workers()

    avatar_keys = {
        "avatar_path", "emotion_items_json", "threshold", "max_volume",
        "max_jump", "max_rotation", "smoothing", "attack", "release",
        "max_scale", "margin_left", "margin_right", "margin_top", "margin_bottom",
    }

    if changed_keys & avatar_keys:
        set_avatar_state()

    if changed_keys:
        log("Настройки изменились: " + ", ".join(sorted(changed_keys)))

def restart_workers():
    global worker_started, speech_thread, ai_thread
    was_running = worker_started

    if not was_running:
        return

    log("Перезапуск микрофона/AI без отключения WebSocket...")
    stop_event.set()

    try:
        speech_queue.put_nowait(b"")
    except Exception:
        pass

    try:
        ai_queue.put_nowait("")
    except Exception:
        pass

    try:
        stop_obs_voice()
    except Exception as e:
        log("Не удалось остановить озвучку перед перезапуском: " + str(e))

    for thread in (speech_thread, ai_thread):
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    for q in (speech_queue, ai_queue):
        try:
            while True:
                q.get_nowait()
        except queue.Empty:
            pass
        except Exception:
            pass

    stop_event.clear()
    start_agent_threads()

def start_agent_threads():
    global speech_thread, ai_thread, worker_started

    if ai_thread is None or not ai_thread.is_alive():
        ai_thread = threading.Thread(target=ai_worker, daemon=True, name="VoiceAIWorker")
        ai_thread.start()
        log("AI worker запущен")

    if SETTINGS.get("speech_enabled", True) and (speech_thread is None or not speech_thread.is_alive()):
        speech_thread = threading.Thread(target=speech_worker, daemon=True, name="VoiceSpeechWorker")
        speech_thread.start()

    worker_started = True


def start_workers():
    global worker_started

    if worker_started:
        return

    stop_event.clear()
    start_websocket()
    start_agent_threads()

def stop_workers():
    global worker_started, ws_thread

    current_ws_thread = ws_thread
    was_running = worker_started or (current_ws_thread is not None and current_ws_thread.is_alive())
    if was_running:
        log("Остановка AI Voice Agent и WebSocket...")

    stop_event.set()
    websocket_stop_event.set()

    try:
        speech_queue.put_nowait(b"")
    except Exception:
        pass
    try:
        ai_queue.put_nowait("")
    except Exception:
        pass

    try:
        stop_obs_voice()
    except Exception as e:
        log("Не удалось остановить источник озвучки: " + str(e))

    try:
        set_avatar_state(speaking=False, volume=0.0, jump=0.0, rotation=0.0, scale=1.0)
    except Exception:
        pass

    if current_ws_thread and current_ws_thread.is_alive() and current_ws_thread is not threading.current_thread():
        current_ws_thread.join(timeout=4.0)
        if current_ws_thread.is_alive():
            log_error("WebSocket-поток ещё завершает работу; подождите несколько секунд перед повторной загрузкой")
        else:
            ws_thread = None

    worker_started = False
    if was_running:
        log("AI Voice Agent полностью остановлен")

def script_defaults(settings):
    for key, value in DEFAULT_SETTINGS.items():
        try:
            if isinstance(value, bool): obs.obs_data_set_default_bool(settings, key, value)
            elif isinstance(value, int): obs.obs_data_set_default_int(settings, key, value)
            elif isinstance(value, float): obs.obs_data_set_default_double(settings, key, value)
            else: obs.obs_data_set_default_string(settings, key, str(value))
        except Exception:
            pass

def _write_settings_to_obs(settings):
    for key, value in SETTINGS.items():
        try:
            if isinstance(value, bool): obs.obs_data_set_bool(settings, key, value)
            elif isinstance(value, int): obs.obs_data_set_int(settings, key, value)
            elif isinstance(value, float): obs.obs_data_set_double(settings, key, value)
            else: obs.obs_data_set_string(settings, key, str(value))
        except Exception:
            pass

def stop_speech_hotkey(pressed):
    if pressed:
        log("Горячая клавиша: остановка озвучки")
        stop_event_voice.set()
        speech_restart_event.set()

def listen_push_to_talk_hotkey(pressed):
    global listen_hotkey_pressed, ptt_audio_chunks
    pressed = bool(pressed)

    if pressed:
        with ptt_audio_lock:
            ptt_audio_chunks = []
        ptt_release_event.clear()
        listen_hotkey_pressed = True
        log("Push-to-talk: слушаю, отпусти кнопку для отправки")
    else:
        was_pressed = listen_hotkey_pressed
        listen_hotkey_pressed = False
        if was_pressed and SETTINGS.get("listen_by_hotkey", False):
            ptt_release_event.set()
            log("Push-to-talk: кнопка отпущена, обрабатываю фразу")

def script_save(settings):
    try:
        if listen_hotkey_id != obs.OBS_INVALID_HOTKEY_ID:
            data = obs.obs_hotkey_save(listen_hotkey_id)
            obs.obs_data_set_array(settings, "ai_avatar_voice_listen_hotkey", data)
            obs.obs_data_array_release(data)
        if stop_hotkey_id != obs.OBS_INVALID_HOTKEY_ID:
            data = obs.obs_hotkey_save(stop_hotkey_id)
            obs.obs_data_set_array(settings, "ai_avatar_voice_stop_hotkey", data)
            obs.obs_data_array_release(data)
    except Exception as e:
        log("Не удалось сохранить бинды: " + str(e))

def script_load(settings):
    load_settings()

    global manual_text_buffer
    manual_text_buffer = str(SETTINGS.get("manual_text", "") or "")

    emotion_items = get_emotion_items()
    selected_emotion = next((x for x in emotion_items if x["key"] == SETTINGS.get("emotion_selected_key")), emotion_items[0] if emotion_items else {"key": "neutral", "label": "Нейтральное", "path": ""})
    SETTINGS["emotion_selected_key"] = selected_emotion["key"]
    SETTINGS["emotion_editor_key"] = selected_emotion["key"]
    SETTINGS["emotion_editor_label"] = selected_emotion["label"]
    SETTINGS["emotion_editor_path"] = selected_emotion.get("path", "")
    periodic_items = get_periodic_items()
    selected_periodic = next((x for x in periodic_items if str(x.get("name", "")) == str(SETTINGS.get("periodic_selected_name", ""))), periodic_items[0] if periodic_items else {"name": "", "prompt": "", "chance": 0, "enabled": True})
    SETTINGS["periodic_selected_name"] = selected_periodic.get("name", "")
    SETTINGS["periodic_editor_name"] = selected_periodic.get("name", "")
    SETTINGS["periodic_editor_prompt"] = selected_periodic.get("prompt", "")
    SETTINGS["periodic_editor_chance"] = int(selected_periodic.get("chance", 0) or 0)
    SETTINGS["periodic_editor_enabled"] = bool(selected_periodic.get("enabled", True))

    _write_settings_to_obs(settings)
    script_update(settings)

    global listen_hotkey_id, stop_hotkey_id

    try:
        listen_hotkey_id = obs.obs_hotkey_register_frontend("ai_avatar_voice_listen_hold", "AI Voice: удерживать для прослушивания", listen_push_to_talk_hotkey)
        hotkey_data = obs.obs_data_get_array(settings, "ai_avatar_voice_listen_hotkey")
        obs.obs_hotkey_load(listen_hotkey_id, hotkey_data)
        obs.obs_data_array_release(hotkey_data)
        stop_hotkey_id = obs.obs_hotkey_register_frontend("ai_avatar_voice_stop", "AI Voice: остановить текущую озвучку", stop_speech_hotkey)
        hotkey_data = obs.obs_data_get_array(settings, "ai_avatar_voice_stop_hotkey")
        obs.obs_hotkey_load(stop_hotkey_id, hotkey_data)
        obs.obs_data_array_release(hotkey_data)
    except Exception as e:
        log("Ошибка регистрации биндов: " + str(e))

    log("AI Voice Agent загружен")

    set_avatar_state()
    attach_playback_meter()
    start_workers()
    obs.timer_add(obs_tick, 100)

def script_unload():
    try:
        obs.timer_remove(obs_tick)
    except Exception:
        pass

    stop_workers()
    detach_playback_meter()
    log("AI Voice Agent выгружен")

def obs_tick():
    global last_meter_retry, last_meter_missing_name
    
    try:
        selected_meter_source = str(SETTINGS.get("source_name", "AI Voice")).strip()
        if selected_meter_source != last_meter_missing_name:
            last_meter_missing_name = selected_meter_source
            last_meter_retry = 0.0
        if obs_meter is None and selected_meter_source and time.time() - last_meter_retry >= 3.0:
            last_meter_retry = time.time()
            attach_playback_meter()
    except Exception as e:
        log_error("Повторное подключение измерителя громкости: " + str(e))

    if stop_event_voice.is_set():
        stop_obs_voice()
        set_avatar_state(speaking=False, volume=0.0, jump=0.0, rotation=0.0, scale=1.0)

    if not worker_started:
        return

    if speech_restart_event.is_set():
        speech_restart_event.clear()