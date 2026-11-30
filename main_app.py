import streamlit as st
import json
import os
import time
import google.generativeai as genai
import streamlit.components.v1 as components
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
import gspread
from google.oauth2.service_account import Credentials
import asyncio
import edge_tts
import tempfile
import base64

# --- PAGE CONFIGURATION ---
st.set_page_config(
    page_title="Valluvar 2.0 - Dual Language",
    page_icon="📜",
    layout="centered",
    initial_sidebar_state="collapsed"
)

# ==========================================
# CUSTOM ROUND MIC + LIVE WAVEFORM COMPONENT
# ==========================================
VOICE_MIC_HTML = r"""
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<style>
    * { box-sizing: border-box; }
    html, body {
        margin: 0;
        padding: 0;
        background: transparent;
        overflow: hidden;
        font-family: 'DM Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    .mic-wrapper {
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 4px 2px;
        min-height: 60px;
    }
    .mic-btn {
        width: 52px;
        height: 52px;
        min-width: 52px;
        border-radius: 50%;
        border: 2px solid rgba(255, 255, 255, 0.75);
        background: rgba(255, 255, 255, 0.12);
        cursor: pointer;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        transition: all 0.25s ease;
        outline: none;
        padding: 0;
        -webkit-tap-highlight-color: transparent;
    }
    .mic-btn:hover {
        background: rgba(240, 201, 106, 0.22);
        border-color: #F0C96A;
        transform: scale(1.05);
    }
    .mic-btn.recording {
        background: rgba(255, 75, 75, 0.28);
        border-color: #FF6B6B;
        box-shadow: 0 0 0 0 rgba(255, 107, 107, 0.65);
        animation: pulseRing 1.4s infinite;
    }
    .mic-btn.processing {
        opacity: 0.7;
        cursor: wait;
    }
    @keyframes pulseRing {
        0% { box-shadow: 0 0 0 0 rgba(255, 107, 107, 0.65); }
        70% { box-shadow: 0 0 0 12px rgba(255, 107, 107, 0); }
        100% { box-shadow: 0 0 0 0 rgba(255, 107, 107, 0); }
    }
    .mic-btn svg {
        width: 26px;
        height: 26px;
        fill: #FFFFFF;
        display: block;
    }
    .right-area {
        display: flex;
        flex-direction: column;
        justify-content: center;
        min-width: 0;
        flex: 1;
    }
    .hint-text {
        color: rgba(255, 255, 255, 0.85);
        font-size: 13.5px;
        font-weight: 500;
        line-height: 1.35;
    }
    .error-text {
        color: #FF8A80;
        font-size: 12.5px;
        font-weight: 600;
        line-height: 1.35;
        display: none;
        margin-top: 2px;
    }
    .wave-container {
        display: none;
        align-items: center;
        gap: 10px;
    }
    .wave-container.active {
        display: flex;
    }
    #waveCanvas {
        width: 170px;
        max-width: 55vw;
        height: 44px;
        display: block;
    }
    .stop-hint {
        color: #F0C96A;
        font-size: 12px;
        font-weight: 600;
        white-space: nowrap;
    }
</style>
</head>
<body>
<div class="mic-wrapper">
    <button id="micBtn" class="mic-btn" type="button" aria-label="Click to Speak">
        <svg id="micIcon" viewBox="0 0 24 24">
            <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm5.91-3c-.49 0-.9.36-.98.85C16.52 14.2 14.47 16 12 16s-4.52-1.8-4.93-4.15c-.08-.49-.49-.85-.98-.85-.61 0-1.09.54-1 1.14.49 3 2.89 5.35 5.91 5.78V20c0 .55.45 1 1 1s1-.45 1-1v-2.08c3.02-.43 5.42-2.78 5.91-5.78.1-.6-.39-1.14-1-1.14z"/>
        </svg>
        <svg id="stopIcon" viewBox="0 0 24 24" style="display:none;">
            <rect x="6" y="6" width="12" height="12" rx="2.5" fill="#FFFFFF"/>
        </svg>
    </button>

    <div class="right-area">
        <div id="hintText" class="hint-text">(Click &amp; Speak / கிளிக் செய்து பேசவும்)</div>
        <div id="waveContainer" class="wave-container">
            <canvas id="waveCanvas" width="170" height="44"></canvas>
            <span id="stopHint" class="stop-hint">Stop</span>
        </div>
        <div id="errorText" class="error-text"></div>
    </div>
</div>

<script>
    const micBtn = document.getElementById("micBtn");
    const micIcon = document.getElementById("micIcon");
    const stopIcon = document.getElementById("stopIcon");
    const hintText = document.getElementById("hintText");
    const waveContainer = document.getElementById("waveContainer");
    const stopHint = document.getElementById("stopHint");
    const errorText = document.getElementById("errorText");
    const canvas = document.getElementById("waveCanvas");
    const ctx = canvas.getContext("2d");

    let cfg = {
        hint: "(Click & Speak / கிளிக் செய்து பேசவும்)",
        stopHint: "நிறுத்த கிளிக் செய்க",
        processing: "குரலை எழுத்தாக மாற்றுகிறது...",
        errPerm: "மைக் அனுமதி தேவை (Browser-ல் Allow கொடுத்து மீண்டும் கிளிக் செய்க)"
    };

    let isRecording = false;
    let isProcessing = false;
    let mediaStream = null;
    let mediaRecorder = null;
    let audioCtx = null;
    let analyser = null;
    let animId = null;
    let chunks = [];

    function sendMsg(type, payload) {
        window.parent.postMessage(Object.assign({ isStreamlitMessage: true, type: type }, payload || {}), "*");
    }

    function updateHeight() {
        const h = Math.max(66, document.body.scrollHeight + 4);
        sendMsg("streamlit:setFrameHeight", { height: h });
    }

    window.addEventListener("message", function(event) {
        const data = event.data;
        if (!data || data.type !== "streamlit:render") return;
        if (data.args) {
            if (data.args.hint) cfg.hint = data.args.hint;
            if (data.args.stop_hint) cfg.stopHint = data.args.stop_hint;
            if (data.args.processing) cfg.processing = data.args.processing;
            if (data.args.err_perm) cfg.errPerm = data.args.err_perm;
        }
        if (!isRecording) {
            isProcessing = false;
            micBtn.classList.remove("processing");
            hintText.textContent = cfg.hint;
            hintText.style.display = "block";
            waveContainer.classList.remove("active");
            stopHint.textContent = cfg.stopHint;
        }
        updateHeight();
    });

    function showError(msg) {
        errorText.textContent = msg;
        errorText.style.display = "block";
        updateHeight();
    }

    function clearError() {
        errorText.textContent = "";
        errorText.style.display = "none";
    }

    function drawWave() {
        if (!isRecording || !analyser) return;
        animId = requestAnimationFrame(drawWave);
        const bufLen = analyser.frequencyBinCount;
        const dataArray = new Uint8Array(bufLen);
        analyser.getByteFrequencyData(dataArray);

        ctx.clearRect(0, 0, canvas.width, canvas.height);
        const barCount = 24;
        const gap = 3;
        const barWidth = Math.floor((canvas.width - (barCount - 1) * gap) / barCount);
        const centerY = canvas.height / 2;

        for (let i = 0; i < barCount; i++) {
            const idx = Math.floor((i * bufLen) / barCount);
            const val = dataArray[idx] / 255.0;
            const barHeight = Math.max(4, val * (canvas.height - 6));
            const x = i * (barWidth + gap);
            const y = centerY - barHeight / 2;

            ctx.fillStyle = val > 0.35 ? "#F0C96A" : "rgba(255, 255, 255, 0.85)";
            ctx.beginPath();
            if (ctx.roundRect) {
                ctx.roundRect(x, y, barWidth, barHeight, 3);
            } else {
                ctx.rect(x, y, barWidth, barHeight);
            }
            ctx.fill();
        }
    }

    function downsampleBuffer(buffer, inputRate, outputRate) {
        if (outputRate >= inputRate) return buffer;
        const ratio = inputRate / outputRate;
        const newLength = Math.round(buffer.length / ratio);
        const result = new Float32Array(newLength);
        let offsetResult = 0;
        let offsetBuffer = 0;
        while (offsetResult < result.length) {
            const nextOffsetBuffer = Math.round((offsetResult + 1) * ratio);
            let accum = 0, count = 0;
            for (let i = offsetBuffer; i < nextOffsetBuffer && i < buffer.length; i++) {
                accum += buffer[i];
                count++;
            }
            result[offsetResult] = count > 0 ? accum / count : 0;
            offsetResult++;
            offsetBuffer = nextOffsetBuffer;
        }
        return result;
    }

    function encodeWAV(samples, sampleRate) {
        const buffer = new ArrayBuffer(44 + samples.length * 2);
        const view = new DataView(buffer);
        function writeStr(offset, str) {
            for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
        }
        writeStr(0, "RIFF");
        view.setUint32(4, 36 + samples.length * 2, true);
        writeStr(8, "WAVE");
        writeStr(12, "fmt ");
        view.setUint32(16, 16, true);
        view.setUint16(20, 1, true);
        view.setUint16(22, 1, true);
        view.setUint32(24, sampleRate, true);
        view.setUint32(28, sampleRate * 2, true);
        view.setUint16(32, 2, true);
        view.setUint16(34, 16, true);
        writeStr(36, "data");
        view.setUint32(40, samples.length * 2, true);

        let offset = 44;
        for (let i = 0; i < samples.length; i++, offset += 2) {
            const s = Math.max(-1, Math.min(1, samples[i]));
            view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
        }
        return buffer;
    }

    function arrayBufferToBase64(buffer) {
        let binary = "";
        const bytes = new Uint8Array(buffer);
        const chunkSize = 8192;
        for (let i = 0; i < bytes.length; i += chunkSize) {
            const chunk = bytes.subarray(i, i + chunkSize);
            binary += String.fromCharCode.apply(null, chunk);
        }
        return btoa(binary);
    }

    function sendAudioToPython(b64, mime) {
        sendMsg("streamlit:setComponentValue", {
            value: { b64: b64, mime: mime, id: String(Date.now()) },
            dataType: "json"
        });
    }

    async function processBlob(blob) {
        try {
            const arrayBuf = await blob.arrayBuffer();
            const decodeCtx = new (window.AudioContext || window.webkitAudioContext)();
            const decoded = await decodeCtx.decodeAudioData(arrayBuf.slice(0));
            const channelData = decoded.getChannelData(0);
            const targetRate = 16000;
            const downsampled = downsampleBuffer(channelData, decoded.sampleRate, targetRate);
            const wavBuf = encodeWAV(downsampled, targetRate);
            try { await decodeCtx.close(); } catch (e) {}
            sendAudioToPython(arrayBufferToBase64(wavBuf), "audio/wav");
        } catch (err) {
            const reader = new FileReader();
            reader.onloadend = function() {
                const res = reader.result || "";
                const b64 = res.indexOf(",") !== -1 ? res.split(",")[1] : "";
                const cleanMime = (blob.type || "audio/webm").split(";")[0];
                if (b64) {
                    sendAudioToPython(b64, cleanMime);
                } else {
                    isProcessing = false;
                    micBtn.classList.remove("processing");
                    hintText.textContent = cfg.hint;
                }
            };
            reader.readAsDataURL(blob);
        }
    }

    async function startRecording() {
        clearError();
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            showError(cfg.errPerm);
            return;
        }
        try {
            mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
            chunks = [];

            let options = {};
            const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"];
            if (window.MediaRecorder && MediaRecorder.isTypeSupported) {
                for (let i = 0; i < candidates.length; i++) {
                    if (MediaRecorder.isTypeSupported(candidates[i])) {
                        options = { mimeType: candidates[i] };
                        break;
                    }
                }
            }

            mediaRecorder = new MediaRecorder(mediaStream, options);
            mediaRecorder.ondataavailable = function(e) {
                if (e.data && e.data.size > 0) chunks.push(e.data);
            };
            mediaRecorder.onstop = function() {
                const blobType = (mediaRecorder && mediaRecorder.mimeType) || "audio/webm";
                const blob = new Blob(chunks, { type: blobType });
                if (blob.size > 100) {
                    processBlob(blob);
                } else {
                    isProcessing = false;
                    micBtn.classList.remove("processing");
                    hintText.textContent = cfg.hint;
                    hintText.style.display = "block";
                }
            };

            audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            if (audioCtx.state === "suspended") await audioCtx.resume();
            const source = audioCtx.createMediaStreamSource(mediaStream);
            analyser = audioCtx.createAnalyser();
            analyser.fftSize = 64;
            analyser.smoothingTimeConstant = 0.72;
            source.connect(analyser);

            mediaRecorder.start();
            isRecording = true;

            micBtn.classList.add("recording");
            micIcon.style.display = "none";
            stopIcon.style.display = "block";
            hintText.style.display = "none";
            stopHint.textContent = cfg.stopHint;
            waveContainer.classList.add("active");
            drawWave();
            updateHeight();
        } catch (err) {
            showError(cfg.errPerm);
            if (mediaStream) {
                mediaStream.getTracks().forEach(t => t.stop());
                mediaStream = null;
            }
        }
    }

    function stopRecording() {
        isRecording = false;
        isProcessing = true;
        if (animId) {
            cancelAnimationFrame(animId);
            animId = null;
        }
        micBtn.classList.remove("recording");
        micBtn.classList.add("processing");
        stopIcon.style.display = "none";
        micIcon.style.display = "block";
        waveContainer.classList.remove("active");
        hintText.textContent = cfg.processing;
        hintText.style.display = "block";

        try {
            if (mediaRecorder && mediaRecorder.state !== "inactive") {
                mediaRecorder.stop();
            }
        } catch (e) {}
        if (mediaStream) {
            mediaStream.getTracks().forEach(t => t.stop());
            mediaStream = null;
        }
        if (audioCtx) {
            try { audioCtx.close(); } catch (e) {}
            audioCtx = null;
            analyser = null;
        }
        updateHeight();
    }

    micBtn.addEventListener("click", function() {
        if (isProcessing) return;
        if (isRecording) {
            stopRecording();
        } else {
            startRecording();
        }
    });

    sendMsg("streamlit:componentReady", { apiVersion: 1 });
    updateHeight();
</script>
</body>
</html>
"""

@st.cache_resource
def load_voice_mic_component():
    comp_dir = os.path.join(tempfile.gettempdir(), "valluvar_voice_mic_v1")
    os.makedirs(comp_dir, exist_ok=True)
    index_path = os.path.join(comp_dir, "index.html")
    with open(index_path, "w", encoding="utf-8") as f:
        f.write(VOICE_MIC_HTML)
    return components.declare_component("valluvar_voice_mic_v1", path=comp_dir)

custom_voice_mic = load_voice_mic_component()

# ==========================================
# MICROSOFT EDGE TTS (VALLUVAR NEURAL VOICE)
# ==========================================
def generate_edge_tts_audio(text_to_read, lang_code, unique_id):
    try:
        voice = 'ta-IN-ValluvarNeural' if lang_code == "தமிழ்" else 'en-US-ChristopherNeural'

        async def amain():
            communicate = edge_tts.Communicate(text_to_read, voice)
            with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as fp:
                temp_path = fp.name
            await communicate.save(temp_path)
            return temp_path

        temp_audio_path = asyncio.run(amain())

        with open(temp_audio_path, "rb") as audio_file:
            audio_bytes = audio_file.read()

        b64 = base64.b64encode(audio_bytes).decode()

        audio_html = (
            f'<audio id="{unique_id}" controls '
            f'style="width: 100%; height: 40px; margin-top: 15px; border-radius: 8px; outline: none;">'
            f'<source src="data:audio/mp3;base64,{b64}" type="audio/mp3"></audio>'
        )

        os.remove(temp_audio_path)
        return audio_html
    except Exception as e:
        return f"<p style='color:#FF8A80; font-size:12px;'>Audio generation error: {e}</p>"

# ==========================================
# DATA LOGGING SYSTEM (GOOGLE SHEETS)
# ==========================================
def log_to_gsheets(mode, query, response):
    try:
        if "gcp_service_account" not in st.secrets:
            return
        scopes = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
        creds = Credentials.from_service_account_info(st.secrets["gcp_service_account"], scopes=scopes)
        client = gspread.authorize(creds)
        sheet = client.open("Valluvar Records").sheet1
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        clean_response = str(response).replace('\n', ' ').replace('\r', '')
        sheet.append_row([timestamp, mode, query, clean_response])
    except Exception:
        pass

# ==========================================
# EMAIL ALERT SYSTEM
# ==========================================
def send_error_alert(error_message):
    try:
        if "email" not in st.secrets:
            return
        sender_email = st.secrets["email"]["sender"]
        sender_password = st.secrets["email"]["password"]
        receiver_email = st.secrets["email"]["receiver"]
        subject = "URGENT: Valluvar App API Error!"
        body = f"Error Details:\n{error_message}"
        msg = MIMEMultipart()
        msg['From'] = sender_email
        msg['To'] = receiver_email
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain'))
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, receiver_email, msg.as_string())
        server.quit()
    except Exception:
        pass

# ==========================================
# ELITE 3D UI SCRIPT & MOBILE OPTIMIZATION
# ==========================================
def inject_custom_css_and_js():
    st.markdown("""
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Cinzel:wght@400;600;700;900&family=DM+Sans:wght@300;400;500;600;700&family=Noto+Serif+Tamil:wght@400;700&display=swap');

            /* BASE THEME - FORCE DARK MODE OVERRIDE */
            [data-testid="stAppViewContainer"] {
                background: #050D1F !important;
                background-image: radial-gradient(circle at 50% 0%, #0D1F3C 0%, #050D1F 70%);
                color: #FFFFFF !important; font-family: 'DM Sans', sans-serif !important;
            }
            [data-testid="stHeader"] { background: transparent !important; }
            #MainMenu, header, footer, .stDeployButton {visibility: hidden;}
            p, span, div, label { color: #FFFFFF !important; }

            /* AMBIENT BLOBS */
            .bg-blobs { position: fixed; inset: 0; z-index: 0; pointer-events: none; overflow: hidden; }
            .bg-blobs::before, .bg-blobs::after { content: ''; position: absolute; border-radius: 50%; filter: blur(80px); opacity: 0.5; animation: blobFloat 8s ease-in-out infinite; }
            .bg-blobs::before { width: 400px; height: 400px; background: rgba(201,168,76,0.07); top: -100px; left: -100px; }
            .bg-blobs::after { width: 500px; height: 500px; background: rgba(20,50,150,0.12); bottom: -150px; right: -100px; animation-delay: -3s; }
            @keyframes blobFloat { 0%, 100% { transform: translate(0,0) scale(1); } 50% { transform: translate(20px,-20px) scale(1.05); } }

            /* PURE CSS MODAL IMPLEMENTATION */
            #modal-toggle { display: none; }
            .about-btn { display: inline-block; cursor: pointer; color: #F0C96A !important; font-size: 13px; font-weight: 700; letter-spacing: 1px; margin-top: 15px; padding: 6px 18px; border: 1px solid rgba(201,168,76,0.3); border-radius: 20px; background: rgba(255,255,255,0.05); transition: all 0.3s ease; font-family: 'DM Sans', sans-serif; }
            .about-btn:hover { background: rgba(201,168,76,0.15); border-color: #F0C96A; box-shadow: 0 0 15px rgba(201,168,76,0.2); }
            .modal-overlay { position: fixed; top: 0; left: 0; width: 100vw; height: 100vh; background: rgba(5,13,31,0.85); backdrop-filter: blur(8px); z-index: 99999; display: flex; align-items: center; justify-content: center; opacity: 0; visibility: hidden; transition: all 0.3s ease; padding: 12px; box-sizing: border-box; }
            #modal-toggle:checked ~ .modal-overlay { opacity: 1; visibility: visible; }
            .modal-box { background: linear-gradient(145deg, rgba(15,28,58,0.98), rgba(5,13,31,0.98)); border: 1px solid #F0C96A; border-radius: 20px; padding: 30px; width: 90%; max-width: 450px; max-height: 85vh; overflow-y: auto; box-sizing: border-box; position: relative; z-index: 100000; transform: scale(0.8) translateY(20px); transition: all 0.4s cubic-bezier(0.175, 0.885, 0.32, 1.275); text-align: center; box-shadow: 0 20px 50px rgba(0,0,0,0.8); }
            #modal-toggle:checked ~ .modal-overlay .modal-box { transform: scale(1) translateY(0); }
            .close-btn { position: absolute; top: 12px; right: 18px; color: #F0C96A !important; cursor: pointer; font-size: 22px; font-weight: bold; transition: 0.2s; }
            .close-btn:hover { color: #FFF !important; transform: scale(1.1); }
            .modal-bg-close { position: absolute; top: 0; left: 0; width: 100%; height: 100%; z-index: 99999; cursor: default; }

            /* AGGRESSIVE LANGUAGE DROPDOWN FIX */
            div[data-testid="stSelectbox"] label p { color: #F0C96A !important; font-weight: 800 !important; font-size: 16px !important; }
            div[data-testid="stSelectbox"] div[data-baseweb="select"] > div { background-color: #0D1F3C !important; border: 2px solid rgba(201,168,76,0.5) !important; border-radius: 12px !important; }
            div[data-testid="stSelectbox"] div[data-baseweb="select"] span { color: #FFFFFF !important; -webkit-text-fill-color: #FFFFFF !important; font-weight: 800 !important; font-size: 16px !important; }
            div[data-testid="stSelectbox"] div[data-baseweb="select"] svg { fill: #C9A84C !important; }
            div[data-baseweb="popover"], div[data-baseweb="popover"] > div, ul[role="listbox"], div[role="listbox"] { background-color: #050D1F !important; }
            div[data-baseweb="popover"] > div { border: 1px solid #C9A84C !important; box-shadow: 0 8px 32px rgba(0,0,0,0.9) !important; }
            ul[role="listbox"] li, div[role="listbox"] li { background-color: #050D1F !important; color: #FFFFFF !important; -webkit-text-fill-color: #FFFFFF !important; font-weight: 700 !important; font-size: 16px !important; padding: 12px 18px !important; }
            ul[role="listbox"] li:hover, ul[role="listbox"] li[aria-selected="true"], div[role="listbox"] li:hover { background-color: #152A5A !important; color: #F0C96A !important; -webkit-text-fill-color: #F0C96A !important; font-weight: 800 !important; }

            /* CUSTOM VOICE MIC IFRAME CLEAN STYLING */
            iframe[title*="valluvar_voice_mic"] {
                background: transparent !important;
                border: none !important;
                width: 100% !important;
                max-width: 100% !important;
            }

            /* RADIO BUTTONS */
            div[role="radiogroup"] { background: linear-gradient(145deg, rgba(15,28,58,0.6) 0%, rgba(8,16,38,0.8) 100%); padding: 15px; border-radius: 20px; border: 1px solid rgba(201,168,76,0.2); box-shadow: 0 10px 30px rgba(0,0,0,0.5), inset 0 1px 0 rgba(255,255,255,0.05); display: flex; justify-content: center; gap: 15px; margin-bottom: 30px; flex-wrap: wrap; }
            div[role="radiogroup"] label { background: rgba(255,255,255,0.08) !important; border-radius: 12px !important; border: 1px solid rgba(201,168,76,0.3) !important; padding: 12px 24px !important; cursor: pointer; }
            div[role="radiogroup"] label p, div[role="radiogroup"] label span, div[role="radiogroup"] label div { color: #FFFFFF !important; -webkit-text-fill-color: #FFFFFF !important; font-weight: 700 !important; font-size: 15px !important; text-shadow: 0 1px 2px rgba(0,0,0,0.8); }
            div[role="radiogroup"] label[data-checked="true"], div[role="radiogroup"] label:hover { background: linear-gradient(135deg, #152A5A, #0A1835) !important; border-color: #F0C96A !important; box-shadow: 0 8px 20px rgba(10,30,100,0.5) !important; }
            div[role="radiogroup"] label[data-checked="true"] p { color: #F0C96A !important; -webkit-text-fill-color: #F0C96A !important; }

            /* INPUT TEXT FIXES & AUTOFILL FIX */
            .stTextInput label p, .stChatInput label p, .stTextArea label p { color: #C9A84C !important; font-size: 15px !important; font-weight: 700 !important; }
            .stTextInput input, .stChatInput textarea, .stTextArea textarea { background-color: #0D1F3C !important; color: #FFFFFF !important; -webkit-text-fill-color: #FFFFFF !important; caret-color: #F0C96A !important; font-weight: 600 !important; border: 1.5px solid rgba(201,168,76,0.5) !important; border-radius: 16px !important; padding: 15px !important; }
            .stChatInput textarea::placeholder, .stTextInput input::placeholder, .stTextArea textarea::placeholder { color: rgba(255,255,255,0.5) !important; -webkit-text-fill-color: rgba(255,255,255,0.5) !important; }
            .stTextInput input:-webkit-autofill { -webkit-box-shadow: 0 0 0 30px #0D1F3C inset !important; -webkit-text-fill-color: #FFFFFF !important; transition: background-color 5000s ease-in-out 0s; }

            /* RESULT CARDS FIX */
            .result-card { background: linear-gradient(145deg, rgba(15,28,58,0.9), rgba(8,16,38,0.95)); border: 1px solid rgba(201,168,76,0.3); border-left: 4px solid #F0C96A; border-radius: 16px; padding: 30px 35px; box-shadow: 0 8px 32px rgba(0,0,0,0.5); margin-bottom: 25px; text-align: left; overflow: hidden; max-width: 100%; box-sizing: border-box; }
            .result-adhigaaram { display: inline-block; background: rgba(201,168,76,0.15); border: 1px solid rgba(201,168,76,0.3); border-radius: 8px; padding: 8px 16px; font-size: 14.5px; font-weight: 700; color: #F0C96A !important; margin-bottom: 15px; letter-spacing: 0.5px; max-width: 100%; box-sizing: border-box; word-wrap: break-word; }
            .verdict-text { font-size: 17px !important; color: #FFFFFF !important; line-height: 1.9 !important; margin-top: 10px; }
            .kural-meaning { margin-top: 20px; padding-top: 20px; border-top: 1px solid rgba(201,168,76,0.2); font-size: 16.5px; color: rgba(255,255,255,0.9) !important; line-height: 1.9; letter-spacing: 0.3px;}
            .card-advice, .card-solution, .card-warning { padding: 30px !important; line-height: 1.9; margin-top: 15px; margin-bottom: 25px;}

            /* STRICT EERADI VENBA ALIGNMENT & SCROLLBAR FIX */
            .kural-block { margin: 20px 0; padding: 20px; background: rgba(255,255,255,0.05); border-radius: 12px; border-left: 3px solid #C9A84C; width: 100%; box-sizing: border-box; overflow-x: auto !important; display: block; scrollbar-width: thin; scrollbar-color: #F0C96A rgba(255,255,255,0.08); }
            .kural-block::-webkit-scrollbar { height: 10px !important; display: block !important; -webkit-appearance: none !important; }
            .kural-block::-webkit-scrollbar-track { background: rgba(255,255,255,0.08) !important; border-radius: 10px !important; visibility: visible !important; }
            .kural-block::-webkit-scrollbar-thumb { background: linear-gradient(90deg, #F0C96A, #C9A84C) !important; border-radius: 10px !important; border: 2px solid #050D1F !important; visibility: visible !important; }
            .kural-block::-webkit-scrollbar-thumb:hover { background: #FFFFFF !important; }
            .kural-line1, .kural-line2 { font-family: 'Noto Serif Tamil', serif; font-weight: 700; color: #FFFFFF !important; line-height: 2.0; margin: 0 !important; padding-right: 25px !important; padding-left: 0 !important; padding-top: 0 !important; padding-bottom: 0 !important; width: max-content; text-align: left; }
            .venba-tamil { display: block; width: max-content; min-width: 100%; margin:0; padding:0; }
            .venba-tamil .kural-line1, .venba-tamil .kural-line2 { font-size: clamp(14px, 4vw, 22px); white-space: nowrap !important; display: block; }
            .venba-eng { display: block; width: 100%; }
            .venba-eng .kural-line1, .venba-eng .kural-line2 { font-size: clamp(14px, 4vw, 20px); white-space: normal !important; word-wrap: break-word !important; }

            /* PERCENTAGES */
            .percentage-container { display: flex; flex-wrap: wrap; justify-content: space-around; background: rgba(13,28,56,0.8); border: 1px solid rgba(201,168,76,0.3); border-radius: 16px; padding: 15px; margin-bottom: 20px; box-sizing: border-box; }
            .percentage-item { font-size: 15px; font-weight: 700; margin: 5px; color: #FFFFFF !important; padding: 5px 10px; border-radius: 8px; background: rgba(255,255,255,0.05); border: 1px solid rgba(201,168,76,0.2);}

            /* CHAT & BOTTOM BLOCKS */
            [data-testid="stChatMessage"] { background: linear-gradient(145deg, rgba(15,28,58,0.9), rgba(8,16,38,0.95)) !important; border: 1px solid rgba(201,168,76,0.3) !important; border-radius: 16px !important; padding: 25px !important; box-shadow: 0 8px 25px rgba(0,0,0,0.4) !important; margin-bottom: 30px !important; }
            [data-testid="stBottom"] { position: static !important; background-color: transparent !important; }
            [data-testid="stBottomBlock"] { background: transparent !important; border: none !important; padding-bottom: 80px !important; margin-top: 30px;}
            [data-testid="stBottomBlock"] > div, .stChatInputContainer { background: transparent !important; }
            .stButton button { background: linear-gradient(135deg, #F0C96A, #C9A84C) !important; color: #050D1F !important; -webkit-text-fill-color: #050D1F !important; font-weight: 800 !important; font-size: 16px !important; border: none !important; border-radius: 12px !important; padding: 10px 25px !important; box-shadow: 0 8px 20px rgba(201,168,76,0.3) !important; width: 100%; }
            .footer-nav { position: fixed; left: 0; bottom: 0; width: 100%; min-height: 50px; height: auto; padding: 8px 12px; box-sizing: border-box; background: #050D1F; border-top: 1px solid rgba(201,168,76,0.3); color: #C9A84C; text-align: center; display: flex; flex-direction: column; justify-content: center; z-index: 2000;}
            .footer-nav p { margin: 0 !important; font-size: 13px; line-height: 1.4; }
            div.block-container { padding-top: 2rem; padding-bottom: 130px; position: relative; z-index: 10; }

            @media (max-width: 768px) {
                div.block-container { padding-left: 1rem !important; padding-right: 1rem !important; padding-bottom: 140px !important; }
                .modal-box { width: 95%; padding: 20px; max-height: 85vh; overflow-y: auto; }
                .modal-box h3 { font-size: 18px !important; }
                .modal-box p, .modal-box span { font-size: 13px !important; }
                .result-card { padding: 18px 14px; border-radius: 12px; margin-bottom: 20px; overflow: hidden; width: 100%; max-width: 100%; box-sizing: border-box; }
                .card-advice, .card-solution, .card-warning { padding: 18px 14px !important; }
                .result-adhigaaram { font-size: 13px; padding: 6px 12px; }
                .verdict-text { font-size: 15.5px !important; line-height: 1.8 !important; }
                .kural-meaning { font-size: 15px; line-height: 1.8; }
                div[role="radiogroup"] { padding: 10px; gap: 8px; }
                div[role="radiogroup"] label { padding: 10px 10px !important; flex-grow: 1; text-align: center; }
                div[role="radiogroup"] label p, div[role="radiogroup"] label span { font-size: 12px !important; }
                .kural-block { padding: 12px 10px; width: 100%; box-sizing: border-box; overflow-x: auto !important; overflow-y: hidden; -webkit-overflow-scrolling: touch !important; display: block; }
                .kural-block::-webkit-scrollbar { display: block !important; height: 6px !important; -webkit-appearance: none !important; }
                .kural-block::-webkit-scrollbar-track { background: rgba(255,255,255,0.08) !important; visibility: visible !important; }
                .kural-block::-webkit-scrollbar-thumb { background: #F0C96A !important; border-radius: 10px !important; visibility: visible !important; }
                .venba-tamil { width: max-content !important; display: block; }
                .venba-tamil .kural-line1, .venba-tamil .kural-line2 { font-size: clamp(11px, 3.3vw, 16px) !important; letter-spacing: -0.1px !important; white-space: nowrap !important; padding-right: 20px !important; margin: 0 !important; display: block; width: max-content !important; }
                .stChatInput textarea, .stTextInput input, .stTextArea textarea { font-size: 14px !important; }
                [data-testid="stChatMessage"] { padding: 15px 12px !important; }
                .percentage-item { font-size: 13.5px; }
                .footer-nav p { font-size: 11px !important; }
            }
        </style>
    """, unsafe_allow_html=True)

    components.html("""
        <script>
            function initEliteUI() {
                const doc = window.parent.document;
                const selectors = ['#MainMenu', 'header', 'footer', '.stDeployButton'];
                selectors.forEach(s => { const els = doc.querySelectorAll(s); els.forEach(e => e.style.display = 'none'); });

                doc.querySelectorAll('div[data-baseweb="select"] > div').forEach(el => {
                    el.style.backgroundColor = '#0D1F3C';
                    el.style.setProperty("background-color", "#0D1F3C", "important");
                });
                doc.querySelectorAll('ul[role="listbox"]').forEach(el => {
                    el.style.backgroundColor = '#050D1F';
                    el.style.setProperty("background-color", "#050D1F", "important");
                });
            }
            setInterval(initEliteUI, 150);
        </script>
    """, height=0, width=0)

inject_custom_css_and_js()
st.markdown('<div class="bg-blobs"></div>', unsafe_allow_html=True)

# --- HEADER ---
st.markdown("""
<div style="display: flex; flex-direction: column; align-items: center; justify-content: center; margin-bottom: 10px; animation: fadeSlideUp 0.8s ease;">
<span style="font-family: 'Cinzel', serif; font-size: clamp(28px, 6vw, 45px); font-weight: 900; letter-spacing: 2px; background: linear-gradient(135deg, #FFFFFF 30%, #F0C96A 60%, #FFFFFF 90%); -webkit-background-clip: text; -webkit-text-fill-color: transparent; line-height: 1; text-align: center;">VALLUVAR 2.0</span>
<p style="font-size: 13px; font-weight: 600; letter-spacing: 2.5px; text-transform: uppercase; color: rgba(201,168,76,0.8); margin-top: 12px; text-align: center;">திருக்குறள் மின்னுலகம்</p>

<input type="checkbox" id="modal-toggle">
<label for="modal-toggle" class="about-btn">&#8505; About Software</label>

<div class="modal-overlay">
<label for="modal-toggle" class="modal-bg-close"></label>
<div class="modal-box">
<label for="modal-toggle" class="close-btn">&times;</label>
<h3 style="color: #F0C96A !important; font-size: 22px; font-family: 'Cinzel', serif; margin-top:0; margin-bottom: 15px;">VALLUVAR 2.0</h3>

<p style="color: #FFFFFF !important; font-size: 14px; line-height: 1.6; margin-bottom: 15px; text-align: center;">
வாழ்க்கையில் பிரச்சனைகளா? உங்கள் அனைத்து உளவியல் போராட்டங்களுக்கும் வள்ளுவரின் 1330 குறள்கள் வழியே தீர்வு காண்போம்.<br><br>
<i style="color: rgba(255,255,255,0.8); font-size: 13.5px;">Facing life&#39;s challenges? Find solutions to all your emotional and psychological struggles through the wisdom of 1330 Thirukkurals.</i>
</p>

<div style="background: rgba(255,255,255,0.05); border: 1px solid rgba(201,168,76,0.2); border-radius: 10px; padding: 15px; margin-bottom: 15px; text-align: left;">
<span style="color: #F0C96A !important; font-weight: bold; font-size: 14px;">&#10024; Key Features:</span><br>
<span style="color: #E0E0E0 !important; font-size: 13px;">&#127760; Dual Language Support (Tamil/Eng)</span><br>
<span style="color: #E0E0E0 !important; font-size: 13px;">&#9878; Contextual Life Verdicts</span><br>
<span style="color: #E0E0E0 !important; font-size: 13px;">&#129302; Interactive AI Mentor</span><br>
<span style="color: #E0E0E0 !important; font-size: 13px;">&#127892; Voice Input Support</span>
</div>

<div style="background: rgba(255,100,100,0.1); border: 1px solid rgba(255,100,100,0.3); border-radius: 10px; padding: 15px; margin-bottom: 15px; text-align: left;">
<span style="color: #FF8A80 !important; font-weight: bold; font-size: 14px;">&#128204; Important Note:</span><br>
<p style="color: #E0E0E0 !important; font-size: 12.5px; line-height: 1.6; margin: 8px 0 0 0;">
<b>1. Scroll to Read:</b> திருக்குறள் வரிகள் நீளமாக இருந்தால், பெட்டியை வலதுபுறம் Scroll / Swipe செய்து முழுமையாக வாசிக்கவும்.<br><br>
<b>2. 100% Privacy:</b> உங்கள் பெயர், முகவரி, Phone Number, IP Address போன்ற எந்த தனிப்பட்ட தரவுகளும் எங்களால் சேகரிக்கப்படாது.
</p>
</div>

<div style="border-top: 1px dashed rgba(201,168,76,0.4); margin-top: 15px; padding-top: 15px; font-size: 13px; color: rgba(255,255,255,0.7) !important;">
Idealogy &amp; Developed by<br><strong style="color: #F0C96A !important; font-size: 15px;">VIGNESH M (MIN E KAVI)</strong>
</div>
</div>
</div>
<div style="width: 200px; height: 1px; background: linear-gradient(90deg, transparent, #C9A84C, transparent); margin: 25px auto 25px;"></div>
</div>
""", unsafe_allow_html=True)

# --- LANGUAGE SELECTOR ---
col1, col2, col3 = st.columns([1, 2, 1])
with col2:
    lang = st.selectbox("🌐 Select Language / மொழி:", ["தமிழ்", "English"])

# ==========================================
# ROTATING FACTS HTML COMPONENT (10 Facts)
# ==========================================
def get_rotating_facts_html():
    return """
    <!DOCTYPE html>
    <html>
    <head>
    <style>
        @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;600;700&display=swap');
        body { margin: 0; padding: 0; background: transparent; overflow: hidden; font-family: 'DM Sans', sans-serif; }
        .fact-box {
            background: rgba(201,168,76,0.15);
            border-left: 4px solid #F0C96A;
            padding: 14px 16px;
            border-radius: 8px;
            box-sizing: border-box;
            display: flex;
            flex-direction: column;
            justify-content: center;
            min-height: 115px;
        }
        .title { color: #F0C96A; font-weight: bold; font-size: 14.5px; margin-bottom: 6px; }
        .content { color: #FFFFFF; font-size: 14px; line-height: 1.55; transition: opacity 0.5s ease-in-out; }
        @media (max-width: 480px) {
            .fact-box { padding: 12px 14px; min-height: 120px; }
            .title { font-size: 13.5px; }
            .content { font-size: 13px; line-height: 1.5; }
        }
    </style>
    </head>
    <body>
    <div class="fact-box">
        <div class="title">&#128161; சுவாரஸ்யமான தகவல்:</div>
        <div id="fact-text" class="content">உங்களுக்குத் தெரியுமா? திருக்குறளில் 'தமிழ்' என்ற வார்த்தை ஒரு இடத்தில்கூட இடம்பெறவில்லை!</div>
    </div>
    <script>
        const facts = [
            "உங்களுக்குத் தெரியுமா? திருக்குறளில் 'தமிழ்' என்ற வார்த்தை ஒரு இடத்தில்கூட இடம்பெறவில்லை!",
            "உங்களுக்குத் தெரியுமா? திருக்குறள் அகரத்தில் (அ) தொடங்கி னகரத்தில் (ன்) முடிகிறது.",
            "உங்களுக்குத் தெரியுமா? திருக்குறளில் பயன்படுத்தப்படாத ஒரே எண் 'ஒன்பது' (9).",
            "உங்களுக்குத் தெரியுமா? திருக்குறளில் இடம்பெற்ற ஒரே பழம் 'நெருஞ்சிப்பழம்', விதை 'குன்றிமணி'.",
            "உங்களுக்குத் தெரியுமா? திருக்குறளில் அதிகம் பயன்படுத்தப்பட்ட ஓர் எழுத்து 'னி' (1705 முறை).",
            "உங்களுக்குத் தெரியுமா? திருக்குறள் இதுவரை உலகின் 107க்கும் மேற்பட்ட மொழிகளில் மொழிபெயர்க்கப்பட்டுள்ளது.",
            "உங்களுக்குத் தெரியுமா? திருக்குறளில் ஒரு அதிகாரத்தில் கூட இடம்பெறாத ஒரே உயிரெழுத்து 'ஔ'.",
            "உங்களுக்குத் தெரியுமா? திருக்குறளில் இருமுறை வரும் ஒரே அதிகாரம் 'குறிப்பறிதல்' (அதிகாரம் 71 & 110).",
            "உங்களுக்குத் தெரியுமா? திருக்குறள் மூலத்தை முதன்முதலில் அச்சிட்டவர் தஞ்சை ஞானப்பிரகாசர் (1812).",
            "உங்களுக்குத் தெரியுமா? திருக்குறளில் இடம்பெறும் இரண்டு மரங்கள் 'பனை' மற்றும் 'மூங்கில்'."
        ];
        let idx = 0;
        const textEl = document.getElementById('fact-text');

        setInterval(() => {
            textEl.style.opacity = 0;
            setTimeout(() => {
                idx = (idx + 1) % facts.length;
                textEl.innerText = facts[idx];
                textEl.style.opacity = 1;
            }, 500);
        }, 3000);
    </script>
    </body>
    </html>
    """

# ==========================================
# SMART API KEY ROTATION & VOICE STT
# ==========================================
def get_ai_response(prompt_text):
    key_list = ["key1", "key2", "key3", "key4", "key5"]
    for attempt in range(2):
        for key_name in key_list:
            try:
                api_key = st.secrets.get(key_name)
                if not api_key:
                    continue
                genai.configure(api_key=api_key)
                temp_model = genai.GenerativeModel("gemini-2.5-flash")
                response = temp_model.generate_content(prompt_text)
                return response
            except Exception as e:
                error_str = str(e).lower()
                if "429" in error_str or "quota" in error_str or "exhausted" in error_str:
                    time.sleep(2)
                    continue
                else:
                    continue
    return None

def transcribe_voice_with_gemini(audio_bytes, lang_mode, mime_type="audio/wav"):
    key_list = ["key1", "key2", "key3", "key4", "key5"]
    if lang_mode == "தமிழ்":
        stt_prompt = "இந்த ஆடியோவில் பேசப்பட்டதை மட்டும் துல்லியமாக தமிழ் எழுத்துகளில் எழுதவும். கூடுதல் விளக்கம் எதுவும் வேண்டாம்."
    else:
        stt_prompt = "Transcribe this audio accurately into English text only. Do not add any extra commentary."
    for attempt in range(2):
        for key_name in key_list:
            try:
                api_key = st.secrets.get(key_name)
                if not api_key:
                    continue
                genai.configure(api_key=api_key)
                temp_model = genai.GenerativeModel("gemini-2.5-flash")
                response = temp_model.generate_content([
                    stt_prompt,
                    {"mime_type": mime_type, "data": audio_bytes}
                ])
                if response and response.text:
                    return response.text.strip()
            except Exception as e:
                error_str = str(e).lower()
                if "429" in error_str or "quota" in error_str or "exhausted" in error_str:
                    time.sleep(2)
                    continue
                else:
                    continue
    return ""

@st.cache_data
def load_data():
    file_path = 'thirukkural.json'
    if not os.path.exists(file_path):
        return []
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data.get("kural", data.get("kurals", []))
            return data
    except Exception as e:
        send_error_alert(f"Failed to load thirukkural.json: {e}")
        return []

kurals_list = load_data()

def extract_json_from_text(text):
    try:
        text = text.strip()
        start_idx = text.find('{')
        end_idx = text.rfind('}')
        if start_idx != -1 and end_idx != -1:
            json_str = text[start_idx : end_idx + 1]
            json_str = json_str.replace('\n', ' ').replace('\r', '')
            return json.loads(json_str, strict=False)
        return None
    except Exception:
        return None

def format_strict_venba(line1, line2):
    full_text = str(line1).strip() + " " + str(line2).strip()
    words = full_text.split()
    if len(words) >= 7:
        return " ".join(words[:4]), " ".join(words[4:])
    return line1, line2

def get_kural_from_local(kural_no, lang_mode):
    try:
        k_no = int(str(kural_no).strip()) if kural_no else 1
        if k_no < 1 or k_no > 1330:
            k_no = 1

        for k in kurals_list:
            if int(k.get('Number', k.get('number', k.get('KuralNo', 0)))) == k_no:
                l1, l2 = format_strict_venba(k.get('Line1', k.get('line1', '')), k.get('Line2', k.get('line2', '')))

                if lang_mode == "English":
                    eng_line = k.get('Translation', k.get('translation', k.get('eng', l1)))
                    eng_exp = k.get('explanation', k.get('eng_exp', k.get('Explanation', '')))
                    return {"line1": eng_line, "line2": "", "meaning": eng_exp, "number": k_no}
                else:
                    exp_keys = ['mk', 'tamil_exp', 'vilakkam']
                    tam_exp = next((k[key] for key in exp_keys if k.get(key)), 'விளக்கம் இல்லை')
                    return {"line1": l1, "line2": l2, "meaning": tam_exp, "number": k_no}
    except Exception:
        pass

    if lang_mode == "English":
        return {
            "line1": "'A' leads letters; the Ancient Lord Leads and lords the entire world",
            "line2": "",
            "meaning": "As the letter A is the first of all letters, so the eternal God is first in the world",
            "number": 1
        }
    else:
        return {
            "line1": "அகர முதல எழுத்தெல்லாம் ஆதி",
            "line2": "பகவன் முதற்றே உலகு.",
            "meaning": "அகரம் எழுத்துக்களுக்கு முதன்மை; ஆதிபகவன், உலகில் வாழும் உயிர்களுக்கு முதன்மை",
            "number": 1
        }

def simulate_traffic_control(lang_mode):
    loading_container = st.empty()
    with loading_container.container():
        loading_text = "⏳ வள்ளுவர் சிந்தித்துக்கொண்டிருக்கிறார்..." if lang_mode == "தமிழ்" else "⏳ AI Valluvar is analyzing..."
        st.markdown(f"<h3 style='text-align:center; color:#F0C96A; font-family: Cinzel, serif;'>{loading_text}</h3>", unsafe_allow_html=True)
        progress_bar = st.progress(0)
        time.sleep(1)
        progress_bar.progress(100)
    loading_container.empty()

if lang == "English":
    menu_options = ["🔍 Kural Search", "⚖️ AI Verdict", "🤖 AI Mentor"]
    placeholder_text = "e.g. Friendship, 100, Love"
    btn_search, btn_verdict = "Search", "Get Verdict"
    lbl_advice, lbl_chap, lbl_kno, lbl_exp, lbl_sol, lbl_warn = "📢 Advice:", "📖 Chapter:", "🔢 Kural No:", "💡 Explanation:", "✅ Solution:", "⚠️ Warning:"
else:
    menu_options = ["🔍 குறள் தேடல்", "⚖️ சூழல் தீர்வு", "🤖 AI வள்ளுவர்"]
    placeholder_text = "எ.கா: நட்பு, 100, அன்பு"
    btn_search, btn_verdict = "தேடு", "தீர்வு வழங்கு"
    lbl_advice, lbl_chap, lbl_kno, lbl_exp, lbl_sol, lbl_warn = "📢 அறிவுரை:", "📖 அதிகாரம்:", "🔢 எண்:", "💡 விளக்கம்:", "✅ தீர்வு:", "⚠️ எச்சரிக்கை:"

selected_option = st.radio("", menu_options, horizontal=True)

# ==================================================
# 1. KURAL SEARCH (DARK BANNER + ADHIGAARAM FIX)
# ==================================================
ADHIGAARAMS = [
    ("கடவுள் வாழ்த்து", "The Praise of God"),
    ("வான்சிறப்பு", "The Blessing of Rain"),
    ("நீத்தார் பெருமை", "The Greatness of Ascetics"),
    ("அறன் வலியுறுத்தல்", "Assertion of the Strength of Virtue"),
    ("இல்வாழ்க்கை", "Domestic Life"),
    ("வாழ்க்கைத் துணைநலம்", "The Worth of a Wife"),
    ("மக்கட்பேறு", "The Wealth of Children"),
    ("அன்புடைமை", "The Possession of Love"),
    ("விருந்தோம்பல்", "Hospitality"),
    ("இனியவை கூறல்", "The Utterance of Pleasant Words"),
    ("செய்ந்நன்றி அறிதல்", "Gratitude"),
    ("நடுவு நிலைமை", "Impartiality"),
    ("அடக்கம் உடைமை", "The Possession of Self-restraint"),
    ("ஒழுக்கம் உடைமை", "The Possession of Decorum"),
    ("பிறனில் விழையாமை", "Not Coveting Others Spouse"),
    ("பொறையுடைமை", "The Possession of Patience"),
    ("அழுக்காறாமை", "Not Envying"),
    ("வெஃகாமை", "Not Coveting"),
    ("புறங்கூறாமை", "Not Backbiting"),
    ("பயனில சொல்லாமை", "Against Vain Speaking"),
    ("தீவினையச்சம்", "Dread of Evil Deeds"),
    ("ஒப்புரவறிதல்", "Duty to Society"),
    ("ஈகை", "Giving"),
    ("புகழ்", "Renown"),
    ("அருளுடைமை", "The Possession of Benevolence"),
    ("புலால் மறுத்தல்", "Abstinence from Flesh"),
    ("தவம்", "Penance"),
    ("கூடாவொழுக்கம்", "Imposture"),
    ("கள்ளாமை", "The Absence of Fraud"),
    ("வாய்மை", "Veracity"),
    ("வெகுளாமை", "Restraining Anger"),
    ("இன்னாசெய்யாமை", "Not Doing Evil"),
    ("கொல்லாமை", "Not Killing"),
    ("நிலையாமை", "Instability"),
    ("துறவு", "Renunciation"),
    ("மெய்யுணர்தல்", "Truth-Consciousness"),
    ("அவாவறுத்தல்", "Curbing of Desire"),
    ("ஊழ்", "Fate"),
    ("இறைமாட்சி", "The Greatness of a King"),
    ("கல்வி", "Learning"),
    ("கல்லாமை", "Ignorance"),
    ("கேள்வி", "Hearing"),
    ("அறிவுடைமை", "The Possession of Knowledge"),
    ("குற்றங்கடிதல்", "The Correction of Faults"),
    ("பெரியாரைத் துணைக்கோடல்", "Seeking the Aid of Great Men"),
    ("சிற்றினம் சேராமை", "Avoiding Mean Associations"),
    ("தெரிந்து செயல்வகை", "Acting after Due Consideration"),
    ("வலியறிதல்", "The Knowledge of Power"),
    ("காலமறிதல்", "Knowing the Fitting Time"),
    ("இடனறிதல்", "Knowing the Place"),
    ("தெரிந்து தெளிதல்", "Selection and Confidence"),
    ("தெரிந்து வினையாடல்", "Selection and Employment"),
    ("சுற்றந்தழால்", "Cherishing Kindred"),
    ("பொச்சாவாமை", "Unforgetfulness"),
    ("செங்கோன்மை", "The Right Sceptre"),
    ("கொடுங்கோன்மை", "The Cruel Sceptre"),
    ("வெருவந்த செய்யாமை", "Absence of Terrorism"),
    ("கண்ணோட்டம்", "Benignity"),
    ("ஒற்றாடல்", "Espionage"),
    ("ஊக்கமுடைமை", "Energy"),
    ("மடியின்மை", "Unsluggishness"),
    ("ஆள்வினையுடைமை", "Manly Effort"),
    ("இடுக்கண் அழியாமை", "Hopefulness in Trouble"),
    ("அமைச்சு", "The Office of Minister"),
    ("சொல்வன்மை", "Power in Speech"),
    ("வினைத்தூய்மை", "Purity in Action"),
    ("வினைத்திட்பம்", "Power in Action"),
    ("வினைசெயல்வகை", "The Mode of Action"),
    ("தூது", "The Envoy"),
    ("மன்னரைச் சேர்ந்தொழுகல்", "Conduct in Presence of King"),
    ("குறிப்பறிதல்", "Knowledge of Indications"),
    ("அவையறிதல்", "Knowledge of Council Chamber"),
    ("அவையஞ்சாமை", "Not to Dread the Council"),
    ("நாடு", "The Land"),
    ("அரண்", "The Fortification"),
    ("பொருள்செயல்வகை", "Way of Accumulating Wealth"),
    ("படைமாட்சி", "The Excellence of an Army"),
    ("படைச்செருக்கு", "Military Spirit"),
    ("நட்பு", "Friendship"),
    ("நட்பாராய்தல்", "Investigation in Forming Friendships"),
    ("பழைமை", "Familiarity"),
    ("தீ நட்பு", "Evil Friendship"),
    ("கூடாநட்பு", "Unreal Friendship"),
    ("பேதைமை", "Folly"),
    ("புல்லறிவாண்மை", "Petty Conceit"),
    ("இகல்", "Hostility"),
    ("பகைமாட்சி", "The Might of Hatred"),
    ("பகைத்திறந்தெரிதல்", "Knowing the Quality of Hate"),
    ("உட்பகை", "Enmity Within"),
    ("பெரியாரைப் பிழையாமை", "Not Offending the Great"),
    ("பெண்வழிச்சேறல்", "Being Led by Women"),
    ("வரைவின்மகளிர்", "Wanton Women"),
    ("கள்ளுண்ணாமை", "Not Drinking Liquor"),
    ("சூது", "Gambling"),
    ("மருந்து", "Medicine"),
    ("குடிமை", "Nobility"),
    ("மானம்", "Honour"),
    ("பெருமை", "Greatness"),
    ("சான்றாண்மை", "Perfectness"),
    ("பண்புடைமை", "Courtesy"),
    ("நன்றியில் செல்வம்", "Wealth Without Benefaction"),
    ("நாணுடைமை", "Modesty"),
    ("குடிசெயல்வகை", "Maintaining the Family"),
    ("உழவு", "Farming"),
    ("நல்குரவு", "Poverty"),
    ("இரவு", "Mendicancy"),
    ("இரவச்சம்", "Dread of Mendicancy"),
    ("கயமை", "Baseness"),
    ("தகையணங்குறுத்தல்", "Mental Disturbance Caused by Beauty"),
    ("குறிப்பறிதல்", "Recognition of the Signs"),
    ("புணர்ச்சி மகிழ்தல்", "Rejoicing in the Embrace"),
    ("நலம்புனைந்துரைத்தல்", "Praise of Her Beauty"),
    ("காதற்சிறப்புரைத்தல்", "Excellence of Love"),
    ("நாணுத்துறவுரைத்தல்", "Abandonment of Reserve"),
    ("அலரறிவுறுத்தல்", "Announcement of Rumour"),
    ("பிரிவாற்றாமை", "Separation Unendurable"),
    ("படர்மெலிந்திரங்கல்", "Complainings"),
    ("கண்விதுப்பழிதல்", "Eyes Consumed with Grief"),
    ("பசப்புறுபருவரல்", "The Pallid Hue"),
    ("தனிப்படர்மிகுதி", "Solitary Anguish"),
    ("நினைந்தவர்புலம்பல்", "Sad Memories"),
    ("கனவுநிலையுரைத்தல்", "Visions of the Night"),
    ("பொழுதுகண்டிரங்கல்", "Lamentations at Eventide"),
    ("உறுப்புநலனழிதல்", "Wasting Away"),
    ("நெஞ்சொடுகிளத்தல்", "Soliloquy"),
    ("நிறையழிதல்", "Reserve Overcome"),
    ("அவர்வயின்விதும்பல்", "Mutual Desire"),
    ("குறிப்பறிவுறுத்தல்", "Reading of the Signs"),
    ("புணர்ச்சிவிதும்பல்", "Desire for Reunion"),
    ("நெஞ்சொடுபுலத்தல்", "Expostulation with Oneself"),
    ("புலவி", "Pouting"),
    ("புலவி நுணுக்கம்", "Feigned Anger"),
    ("ஊடலுவகை", "Pleasures of Temporary Variance")
]

def get_adhigaaram_info(kural_no, lang_mode):
    try:
        chap_no = (int(kural_no) - 1) // 10 + 1
        if 1 <= chap_no <= 133:
            ta_name, en_name = ADHIGAARAMS[chap_no - 1]
            return chap_no, (en_name if lang_mode == "English" else ta_name)
    except Exception:
        pass
    return "", ""

if selected_option in ["🔍 குறள் தேடல்", "🔍 Kural Search"]:
    if "search_limit" not in st.session_state:
        st.session_state.search_limit = 10
    search_term = st.text_input("தேட வேண்டிய சொல் / Search Keyword:", placeholder=placeholder_text)

    if st.button(btn_search):
        st.session_state.search_limit = 10

    if kurals_list and search_term:
        term = search_term.strip().lower()
        results = []
        for k in kurals_list:
            kno_val = k.get('Number', k.get('number', k.get('KuralNo', '')))
            c_no, c_name = get_adhigaaram_info(kno_val, lang)
            if term in str(k).lower() or term in c_name.lower():
                results.append(k)

        if results:
            total_results = len(results)
            st.markdown(f"""
<div style="background: rgba(25, 135, 84, 0.22); border: 1.5px solid #4CAF50; border-left: 5px solid #4CAF50; border-radius: 12px; padding: 14px 18px; margin: 12px 0 20px 0; color: #FFFFFF !important; font-weight: 700; font-size: 15px;">
&#9989; Found {total_results} results &nbsp;|&nbsp; {total_results} குறள்கள் கிடைத்தன
</div>
""", unsafe_allow_html=True)
            for item in results[:st.session_state.search_limit]:
                venba_class = "venba-eng" if lang == "English" else "venba-tamil"

                if lang == "English":
                    k_line1 = item.get('Translation', item.get('translation', item.get('eng', item.get('Line1', ''))))
                    k_line2 = ""
                    k_mean = item.get('explanation', item.get('eng_exp', 'No explanation available.'))
                else:
                    k_line1, k_line2 = format_strict_venba(item.get('Line1', item.get('line1', '')), item.get('Line2', item.get('line2', '')))
                    exp_keys = ['mk', 'tamil_exp', 'vilakkam']
                    k_mean = next((item[key] for key in exp_keys if item.get(key)), 'விளக்கம் இல்லை')

                kural_line2_html = f'<div class="kural-line2">{k_line2}</div>' if k_line2 else ''
                kno = item.get('Number', item.get('number', item.get('KuralNo', '')))
                chap_no, chap_name = get_adhigaaram_info(kno, lang)
                chap_badge = (
                    f"&#128214; Chapter {chap_no}: {chap_name} &nbsp;|&nbsp; "
                    if (lang == "English" and chap_no)
                    else (f"&#128214; அதிகாரம் {chap_no}: {chap_name} &nbsp;|&nbsp; " if chap_no else "")
                )

                st.markdown(f"""
<div class="result-card">
<div class="result-adhigaaram">{chap_badge}{lbl_kno} {kno}</div>
<div class="kural-block">
<div class="{venba_class}">
<div class="kural-line1">{k_line1}</div>
{kural_line2_html}
</div>
</div>
<div class="kural-meaning"><strong>{lbl_exp}</strong><br>{k_mean}</div>
</div>
""", unsafe_allow_html=True)

            if st.session_state.search_limit < total_results:
                btn_more = (
                    f"⬇️ Show More ({total_results - st.session_state.search_limit})"
                    if lang == "English"
                    else f"⬇️ இன்னும் காட்டு ({total_results - st.session_state.search_limit})"
                )
                if st.button(btn_more):
                    st.session_state.search_limit += 10
                    st.rerun()
        else:
            if search_term:
                st.markdown("""
<div style="background: rgba(240, 201, 106, 0.15); border: 1.5px solid #F0C96A; border-left: 5px solid #F0C96A; border-radius: 12px; padding: 14px 18px; margin: 12px 0; color: #F0C96A !important; font-weight: 700; font-size: 15px;">
&#9888; No related Kural found. / தொடர்புடைய குறள் எதுவும் இல்லை.
</div>
""", unsafe_allow_html=True)

# ==================================================
# 2. VERDICT (ROUND MIC + LIVE WAVEFORM + GEMINI STT)
# ==================================================
elif selected_option in ["⚖️ சூழல் தீர்வு", "⚖️ AI Verdict"]:
    if "verdict_box" not in st.session_state:
        st.session_state["verdict_box"] = ""
    if "last_verdict_audio_id" not in st.session_state:
        st.session_state["last_verdict_audio_id"] = None

    st.markdown(
        f"<p style='color:#F0C96A !important; font-weight:700; font-size:15px; margin-bottom:2px;'>"
        f"{'உங்கள் குழப்பத்தை குரல் மூலம் கூறுக:' if lang == 'தமிழ்' else 'Speak your situation:'}</p>",
        unsafe_allow_html=True
    )

    verdict_rec = custom_voice_mic(
        hint="(Click & Speak / கிளிக் செய்து பேசவும்)" if lang == "தமிழ்" else "(Click & Speak)",
        stop_hint="நிறுத்த கிளிக் செய்க" if lang == "தமிழ்" else "Click to Stop",
        processing="குரலை எழுத்தாக மாற்றுகிறது..." if lang == "தமிழ்" else "Transcribing voice...",
        err_perm="மைக் அனுமதி தேவை (Browser-ல் Allow கொடுத்து மீண்டும் கிளிக் செய்க)" if lang == "தமிழ்" else "Mic permission required (Allow in browser & retry)",
        key="verdict_voice_mic"
    )

    if verdict_rec and isinstance(verdict_rec, dict) and verdict_rec.get("b64"):
        rec_id = verdict_rec.get("id")
        if rec_id and rec_id != st.session_state["last_verdict_audio_id"]:
            st.session_state["last_verdict_audio_id"] = rec_id
            try:
                audio_bytes = base64.b64decode(verdict_rec["b64"])
                mime_type = verdict_rec.get("mime", "audio/wav")
                with st.spinner("🎙️ குரலை எழுத்தாக மாற்றுகிறது..." if lang == "தமிழ்" else "🎙️ Transcribing voice..."):
                    spoken_text = transcribe_voice_with_gemini(audio_bytes, lang, mime_type)
                    if spoken_text:
                        st.session_state["verdict_box"] = spoken_text
                    else:
                        st.warning("குரலை அடையாளம் காண முடியவில்லை. மீண்டும் பேசவும்." if lang == "தமிழ்" else "Could not recognize voice. Please try again.")
            except Exception:
                st.warning("குரலை அடையாளம் காண முடியவில்லை. மீண்டும் பேசவும்." if lang == "தமிழ்" else "Could not recognize voice. Please try again.")

    user_input = st.text_area("அல்லது இங்கே தட்டச்சு செய்யவும் / Or type here:", key="verdict_box", height=80)

    if st.button(btn_verdict):
        if not user_input.strip():
            st.warning("Please type or speak your question.")
        else:
            simulate_traffic_control(lang)

            fact_placeholder = st.empty()
            with fact_placeholder:
                components.html(get_rotating_facts_html(), height=145)

            with st.spinner("📜 Analyzing your situation..."):
                try:
                    venba_class = "venba-eng" if lang == "English" else "venba-tamil"

                    if lang == "English":
                        prompt = f"""Context: {user_input}. Act as Thiruvalluvar. Reply strictly in JSON.
Analyze the situation and distribute exactly 100% among aram, porul, and inbam based on the philosophy of Valluvar.
CRITICAL RULE: The sum of aram, porul, and inbam MUST EXACTLY equal 100 (e.g., 50 + 20 + 30 = 100).
1. aram (Virtue): The ethical weight of the action. (For evil acts like murder/harm, aram = 0).
2. porul (Wealth/Reality): The material or practical aspect.
3. inbam (Joy): THIRUKKURAL RULE: True joy depends on virtue. If aram is 0, inbam MUST be 0.
CRITICAL GUARDRAILS:
1. DO NOT invent Kurals. Use only real kural_number (1-1330).
2. adhigaaram MUST exactly match the official chapter name for that Kural.
3. TONE: Speak like a wise mentor or a caring friend. Use simple, conversational, and practical English. Keep the length medium (2 to 3 sentences).
Format: {{"verdict": "Your actual short, direct, conversational advice for the situation", "aram": 40, "porul": 30, "inbam": 30, "kural_number": 120, "adhigaaram": "Chapter Name"}}"""
                        lbl_aram, lbl_porul, lbl_inbam = "⚖️ Virtue", "💰 Wealth", "❤️ Peace/Love"
                    else:
                        prompt = f"""சூழல்: {user_input}. நீ திருவள்ளுவர். பதில் JSON-ல் மட்டும்.
பயனர் கேட்கும் செயலை வள்ளுவரின் பார்வையில் பகுப்பாய்வு செய்து, அதில் அறம், பொருள், இன்பம் ஆகியவை எந்த விகிதத்தில் உள்ளன என 100-ஐப் பிரித்துக் கொடுக்கவும்.
மிக முக்கியம்: அறம் + பொருள் + இன்பம் ஆகியவற்றின் கூட்டுத்தொகை கண்டிப்பாக 100 ஆக மட்டுமே இருக்க வேண்டும் (எ.கா: 40 + 30 + 30 = 100).
1. aram (அறம்): செயலின் தர்மம். (கொலை, திருடு போன்ற தீய செயல்களுக்கு அறம் 0 ஆக இருக்க வேண்டும்).
2. porul (பொருள்): செயலின் உலகியல்/பொருளாதார நோக்கம்.
3. inbam (இன்பம்): வள்ளுவர் விதியின்படி அறம் இருந்தால்தான் இன்பம் இருக்கும். aram 0 என்றால், inbam கண்டிப்பாக 0 ஆக இருக்க வேண்டும்.
முக்கிய கட்டுப்பாடுகள் (CRITICAL GUARDRAILS):
1. சொந்தமாக குறளை உருவாக்கக் கூடாது. 1 முதல் 1330 வரை உள்ள உண்மையான kural_number மட்டுமே பயன்படுத்தவும்.
2. adhigaaram பெயர் தேர்ந்தெடுக்கப்பட்ட குறளுக்கு உரியதாக மட்டுமே இருக்க வேண்டும்.
3. மொழிநடை (TONE): அறிவுரை மிகவும் தூய/கடினமான தமிழில் இல்லாமல், ஒரு சக மனிதனிடம் அல்லது நண்பனிடம் இயல்பாகப் பேசுவது போல எளிய தமிழில், நடுத்தர அளவில் (2 அல்லது 3 வாக்கியங்கள்) இருக்க வேண்டும்.
Format: {{"verdict": "சூழலுக்கான உங்களின் எளிய, நேரடியான, இயல்பான அறிவுரை", "aram": 40, "porul": 30, "inbam": 30, "kural_number": 1100, "adhigaaram": "அதிகாரத்தின் பெயர்"}}"""
                        lbl_aram, lbl_porul, lbl_inbam = "⚖️ அறம்", "💰 பொருள்", "❤️ அமைதி/இன்பம்"

                    response = get_ai_response(prompt)
                    if response:
                        res = extract_json_from_text(response.text)
                    else:
                        res = None

                    if res:
                        fact_placeholder.empty()

                        log_to_gsheets("Decision Mode", user_input, res.get('verdict', ''))
                        local_data = get_kural_from_local(res.get('kural_number', 1), lang)
                        kural_line2_html = f'<div class="kural-line2">{local_data["line2"]}</div>' if local_data["line2"] else ''
                        ai_chap = res.get('adhigaaram', 'அதிகாரம்')

                        verdict_text = res.get('verdict', '')
                        if lang == "தமிழ்":
                            audio_text = f"அறிவுரை: {verdict_text}. "
                        else:
                            audio_text = f"Advice: {verdict_text}. "

                        arm = int(res.get('aram', 34))
                        prl = int(res.get('porul', 33))
                        inb = int(res.get('inbam', 33))

                        dynamic_ui_html = f"""<div class="percentage-container">
<span class="percentage-item" style="color:#A5D6A7 !important;">{lbl_aram}: {arm}%</span>
<span class="percentage-item" style="color:#F0C96A !important;">{lbl_porul}: {prl}%</span>
<span class="percentage-item" style="color:#FF8A80 !important;">{lbl_inbam}: {inb}%</span>
</div>"""
                        if lang == "தமிழ்":
                            audio_text += f" இதில், அறம் {arm} சதவிகிதம், பொருள் {prl} சதவிகிதம், இன்பம் {inb} சதவிகிதம் உள்ளது."
                        else:
                            audio_text += f" In this, Virtue is {arm} percent, Wealth is {prl} percent, and Joy is {inb} percent."

                        unique_id = f"audio_verdict_{int(time.time())}"
                        audio_player_html = generate_edge_tts_audio(audio_text, lang, unique_id)

                        st.markdown(f"""
<div class="result-card card-advice">
<div class="result-adhigaaram">{lbl_advice}</div>
<div class="verdict-text">{res.get('verdict')}</div>
{audio_player_html}
</div>
{dynamic_ui_html}
<div class="result-card">
<div class="result-adhigaaram">{lbl_chap} {ai_chap} &nbsp;|&nbsp; {lbl_kno} {local_data['number']}</div>
<div class="kural-block">
<div class="{venba_class}"><div class="kural-line1">{local_data['line1']}</div>{kural_line2_html}</div>
</div>
<div class="kural-meaning"><strong>{lbl_exp}</strong><br>{local_data['meaning']}</div>
</div>
""", unsafe_allow_html=True)
                    else:
                        fact_placeholder.empty()
                        st.error("AI Output Error or Quota Exhausted on all keys.")
                except Exception as e:
                    fact_placeholder.empty()
                    send_error_alert(f"Verdict Generation Error: {e}")
                    st.error(f"Error: {e}")

# ==================================================
# 3. AI MENTOR (ROUND MIC + LIVE WAVEFORM + GEMINI STT)
# ==================================================
elif selected_option in ["🤖 AI வள்ளுவர்", "🤖 AI Mentor"]:
    init_msg = (
        "உங்களால் தீர்க்க முடியாத மனப்போராட்டங்களைச் சொல்லுங்கள். அதற்கான அறிவுரை, தீர்வு மற்றும் செயல்படாவிடில் வரும் அபாயங்களை அறிந்துகொள்ளுங்கள்..."
        if lang == "தமிழ்"
        else "Greetings! I am AI Valluvar. Ask your questions to get wisdom from Thirukkural..."
    )

    if "messages" not in st.session_state:
        st.session_state.messages = [{"role": "assistant", "content": init_msg, "kural_data": None, "audio_html": ""}]

    for msg in st.session_state.messages:
        role = "assistant" if msg["role"] == "assistant" else "user"
        with st.chat_message(role):
            if role == "assistant" and "{" in msg["content"]:
                r = extract_json_from_text(msg["content"])
                if r:
                    venba_class = "venba-eng" if lang == "English" else "venba-tamil"
                    local_data = msg.get("kural_data")
                    if not local_data:
                        local_data = get_kural_from_local(r.get('kural_number', 1), lang)
                    kural_line2_html = f'<div class="kural-line2">{local_data["line2"]}</div>' if local_data["line2"] else ''
                    ai_chap = r.get('adhigaaram', 'அதிகாரம்')

                    st.markdown(f"""
<div class="result-card card-advice">
<div class="result-adhigaaram">{lbl_advice}</div><div class="verdict-text">{r.get('verdict')}</div>
</div>
<div class="result-card">
<div class="result-adhigaaram">{lbl_chap} {ai_chap} &nbsp;|&nbsp; {lbl_kno} {local_data['number']}</div>
<div class="kural-block">
<div class="{venba_class}"><div class="kural-line1">{local_data['line1']}</div>{kural_line2_html}</div>
</div>
<div class="kural-meaning">{local_data['meaning']}</div>
</div>
<div class="result-card card-solution">
<div class="result-adhigaaram">{lbl_sol}</div><div class="verdict-text">{r.get('solution')}</div>
</div>
<div class="result-card card-warning">
<div class="result-adhigaaram">{lbl_warn}</div><div class="verdict-text">{r.get('consequence')}</div>
</div>
{msg.get("audio_html", "")}
""", unsafe_allow_html=True)
                else:
                    st.write(msg["content"])
            else:
                st.write(msg["content"])

    st.markdown("---")
    if "mentor_box" not in st.session_state:
        st.session_state["mentor_box"] = ""
    if "clear_mentor_box" not in st.session_state:
        st.session_state["clear_mentor_box"] = False
    if "last_mentor_audio_id" not in st.session_state:
        st.session_state["last_mentor_audio_id"] = None

    if st.session_state["clear_mentor_box"]:
        st.session_state["mentor_box"] = ""
        st.session_state["clear_mentor_box"] = False

    st.markdown(
        f"<p style='color:#F0C96A !important; font-weight:700; font-size:15px; margin-bottom:2px;'>"
        f"{'வள்ளுவரிடம் குரல் மூலம் கேட்க:' if lang == 'தமிழ்' else 'Speak to Valluvar:'}</p>",
        unsafe_allow_html=True
    )

    mentor_rec = custom_voice_mic(
        hint="(Click & Speak / கிளிக் செய்து பேசவும்)" if lang == "தமிழ்" else "(Click & Speak)",
        stop_hint="நிறுத்த கிளிக் செய்க" if lang == "தமிழ்" else "Click to Stop",
        processing="குரலை எழுத்தாக மாற்றுகிறது..." if lang == "தமிழ்" else "Transcribing voice...",
        err_perm="மைக் அனுமதி தேவை (Browser-ல் Allow கொடுத்து மீண்டும் கிளிக் செய்க)" if lang == "தமிழ்" else "Mic permission required (Allow in browser & retry)",
        key="mentor_voice_mic"
    )

    if mentor_rec and isinstance(mentor_rec, dict) and mentor_rec.get("b64"):
        rec_id = mentor_rec.get("id")
        if rec_id and rec_id != st.session_state["last_mentor_audio_id"]:
            st.session_state["last_mentor_audio_id"] = rec_id
            try:
                audio_bytes = base64.b64decode(mentor_rec["b64"])
                mime_type = mentor_rec.get("mime", "audio/wav")
                with st.spinner("🎙️ குரலை எழுத்தாக மாற்றுகிறது..." if lang == "தமிழ்" else "🎙️ Transcribing voice..."):
                    spoken_text = transcribe_voice_with_gemini(audio_bytes, lang, mime_type)
                    if spoken_text:
                        st.session_state["mentor_box"] = spoken_text
                    else:
                        st.warning("குரலை அடையாளம் காண முடியவில்லை. மீண்டும் பேசவும்." if lang == "தமிழ்" else "Could not recognize voice. Please try again.")
            except Exception:
                st.warning("குரலை அடையாளம் காண முடியவில்லை. மீண்டும் பேசவும்." if lang == "தமிழ்" else "Could not recognize voice. Please try again.")

    prompt_val = st.text_area("கேள்வியை தட்டச்சு செய்யவும் / Type your question:", key="mentor_box", height=80)

    if st.button("அனுப்பு / Send", key="send_mentor_btn"):
        if prompt_val.strip():
            st.session_state.messages.append({"role": "user", "content": prompt_val.strip()})
            st.session_state["clear_mentor_box"] = True
            st.rerun()

    if st.session_state.messages[-1]["role"] == "user":
        prompt_val = st.session_state.messages[-1]["content"]
        with st.chat_message("assistant"):
            fact_placeholder = st.empty()
            with fact_placeholder:
                components.html(get_rotating_facts_html(), height=145)

            with st.spinner("📜 வள்ளுவர் is thinking..."):
                try:
                    venba_class = "venba-eng" if lang == "English" else "venba-tamil"

                    if lang == "English":
                        sys_msg = """Act as Thiruvalluvar. Reply strictly in JSON format.
CRITICAL GUARDRAILS:
1. DO NOT invent or hallucinate any Thirukkural. Only select a real kural_number between 1 and 1330.
2. The adhigaaram MUST exactly match the official Thirukkural chapter name.
3. TONE: Speak like a wise mentor or a caring friend. Use simple, conversational, and practical English. Keep the length medium (2 to 3 sentences).
Format: { "verdict": "Your actual short, direct advice for the situation", "solution": "Actionable, simple, conversational solution spoken from your perspective", "consequence": "A friendly but firm warning if ignored, in simple words", "kural_number": 120, "adhigaaram": "Exact Chapter Name" }"""
                    else:
                        sys_msg = """நீ திருவள்ளுவர். பதில் JSON வடிவில் மட்டும் தமிழில் இருக்க வேண்டும்.
முக்கிய கட்டுப்பாடுகள் (CRITICAL GUARDRAILS):
1. சொந்தமாக திருக்குறளை உருவாக்கக் கூடாது. 1 முதல் 1330 வரை உள்ள உண்மையான குறள் எண்களை (kural_number) மட்டுமே பயன்படுத்த வேண்டும்.
2. adhigaaram சரியான அதிகாரத்தின் பெயராக இருக்க வேண்டும்.
3. மொழிநடை (TONE): மிகவும் தூய தமிழில் இல்லாமல், ஒரு சக மனிதனிடம் / நண்பனிடம் இயல்பாகப் பேசுவது போல எளிய தமிழில் இருக்க வேண்டும். அளவு நடுத்தரமாக (2 அல்லது 3 வாக்கியங்கள்) இருக்க வேண்டும்.
Format: { "verdict": "சூழலுக்கான உங்களின் சுருக்கமான, நேரடியான அறிவுரை", "solution": "திருக்குறளை விளக்காமல், நீங்களே நேரில் சொல்வது போன்ற எளிய, நடைமுறை தீர்வு", "consequence": "இதை பின்பற்றாவிட்டால் வரக்கூடிய விளைவுகள் பற்றிய எச்சரிக்கை (எளிய தமிழில்)", "kural_number": 120, "adhigaaram": "சரியான அதிகாரத்தின் பெயர்" }"""

                    response = get_ai_response(sys_msg + "\n\nQuestion/கேள்வி: " + prompt_val)

                    if response:
                        r = extract_json_from_text(response.text)
                    else:
                        r = None

                    if r:
                        fact_placeholder.empty()

                        log_to_gsheets("Chat Mode", prompt_val, r.get('verdict', ''))
                        local_data = get_kural_from_local(r.get('kural_number', 1), lang)
                        kural_line2_html = f'<div class="kural-line2">{local_data["line2"]}</div>' if local_data["line2"] else ''
                        ai_chap = r.get('adhigaaram', 'அதிகாரம்')

                        if lang == "தமிழ்":
                            audio_text = f"அறிவுரை: {r.get('verdict', '')}. "
                            audio_text += f"குறள்: {local_data['line1']} {local_data['line2']}. "
                            audio_text += f"விளக்கம்: {local_data['meaning']}. "
                            audio_text += f"தீர்வு: {r.get('solution', '')}. "
                            audio_text += f"எச்சரிக்கை: {r.get('consequence', '')}."
                        else:
                            audio_text = f"Advice: {r.get('verdict', '')}. "
                            audio_text += f"Kural: {local_data['line1']}. "
                            audio_text += f"Explanation: {local_data['meaning']}. "
                            audio_text += f"Solution: {r.get('solution', '')}. "
                            audio_text += f"Warning: {r.get('consequence', '')}."

                        unique_id = f"audio_mentor_{int(time.time())}"
                        audio_player_html = generate_edge_tts_audio(audio_text, lang, unique_id)

                        st.markdown(f"""
<div class="result-card card-advice">
<div class="result-adhigaaram">{lbl_advice}</div><div class="verdict-text">{r.get('verdict')}</div>
</div>
<div class="result-card">
<div class="result-adhigaaram">{lbl_chap} {ai_chap} &nbsp;|&nbsp; {lbl_kno} {local_data['number']}</div>
<div class="kural-block">
<div class="{venba_class}"><div class="kural-line1">{local_data['line1']}</div>{kural_line2_html}</div>
</div>
<div class="kural-meaning">{local_data['meaning']}</div>
</div>
<div class="result-card card-solution">
<div class="result-adhigaaram">{lbl_sol}</div><div class="verdict-text">{r.get('solution')}</div>
</div>
<div class="result-card card-warning">
<div class="result-adhigaaram">{lbl_warn}</div><div class="verdict-text">{r.get('consequence')}</div>
</div>
{audio_player_html}
""", unsafe_allow_html=True)
                        st.session_state.messages.append({
                            "role": "assistant",
                            "content": response.text,
                            "kural_data": local_data,
                            "audio_html": audio_player_html
                        })
                    else:
                        fact_placeholder.empty()
                        error_text = "AI Output Error or Quota Exhausted on all keys."
                        st.write(error_text)
                        st.session_state.messages.append({"role": "assistant", "content": error_text, "audio_html": ""})
                except Exception as e:
                    fact_placeholder.empty()
                    send_error_alert(f"AI Mentor Generation Error: {e}")
                    st.error(f"Error: {e}")

# --- FOOTER ---
st.markdown("""
<div class="footer-nav">
<p>&copy; All rights reserved by <strong style="color:#C9A84C !important;">MIN E KAVI (மின்கவி)</strong> &nbsp;|&nbsp; Idealogy &amp; Developed by <strong style="color:#C9A84C !important;">VIGNESH M</strong></p>
</div>
""", unsafe_allow_html=True)
