import ttkbootstrap as ttk
from ttkbootstrap import Window
from tkinter import filedialog, messagebox, scrolledtext
import tkinter as tk
import os
import json
import requests
import subprocess
import tempfile
import re
import threading
from datetime import datetime, timedelta
import sys
import shutil
import string
import webbrowser

# --- MODIFIKASI UNTUK PYINSTALLER ---
# Fungsi untuk mendapatkan jalur ke sumber daya (seperti file ikon atau config).
# Ini penting saat aplikasi dikemas menjadi satu file .exe,
# karena PyInstaller mengekstrak file ke direktori sementara.
def resource_path(relative_path):
    """ Get the absolute path to a resource. This works for development and PyInstaller. """
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)

# --- END MODIFIKASI ---

class AudioPipelineGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Audio Processing Pipeline")

        # Memeriksa ketersediaan FFmpeg dan menampilkan peringatan jika tidak ada.
        self.ffmpeg_available = self.check_ffmpeg_availability()
        if not self.ffmpeg_available:
            self.show_ffmpeg_warning()

        # Set window size
        self.root.minsize(600, 800)
        self.root.geometry("600x800")
        self.root.resizable(True, True)

        # Using ttkbootstrap's darkly theme
        self.setup_styles()

        # --- MODIFIKASI: Gunakan resource_path untuk file config ---
        self.config_file = resource_path("api_config.json")
        self.load_config()

        self.validate_api_keys_on_startup()

        self.processing = False
        self.extracting = False
        self.temp_files = []
        self.temp_dir = None

        # Title generator optimizations
        self.lang_cache = {}
        self.title_cache = {}
        self.generating_titles = False
        self.downloading = False

        try:
            self.setup_ui()
            self.root.after(100, self.refresh_api_lists)
            self.root.after(150, self.refresh_voice_history_ui)
            self.root.after(150, self.refresh_gemini_voice_history_ui)
        except Exception as e:
            messagebox.showerror("UI Error", f"Failed to initialize interface: {e}")

        try:
            # --- MODIFIKASI: Gunakan resource_path untuk file ikon ---
            self.root.iconbitmap(resource_path('app_icon.ico'))
        except:
            pass # Fallback jika icon tidak ada

    def check_ffmpeg_availability(self):
        """Check if FFmpeg and FFprobe are available in system PATH or locally."""
        try:
            ffmpeg_cmd, ffprobe_cmd = self.get_ffmpeg_command()

            if os.path.isabs(ffmpeg_cmd) and os.path.isabs(ffprobe_cmd):
                 if os.path.exists(ffmpeg_cmd) and os.path.exists(ffprobe_cmd):
                    return True

            result = subprocess.run([ffmpeg_cmd, '-version'],
                                  capture_output=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                                  timeout=10)
            if result.returncode != 0:
                return False

            result = subprocess.run([ffprobe_cmd, '-version'],
                                  capture_output=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                                  timeout=10)
            if result.returncode != 0:
                return False

            return True
        except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
            return False

    def show_ffmpeg_warning(self):
        """Show warning if FFmpeg is not available"""
        warning_msg = """FFmpeg tidak ditemukan di sistem!

Aplikasi ini memerlukan FFmpeg untuk:
- Konversi format audio
- Ekstraksi audio dari video
- Analisis durasi file

Silakan:
1. Download FFmpeg dari: https://ffmpeg.org/download.html
2. Extract ke folder (misal: C:\\ffmpeg)
3. Tambahkan folder 'bin' dari hasil extract ke PATH sistem.
4. Restart aplikasi.

ATAU

Letakkan 'ffmpeg.exe' dan 'ffprobe.exe' di folder yang sama dengan aplikasi ini."""
        messagebox.showwarning("FFmpeg Required", warning_msg)

    def get_ffmpeg_command(self):
        """Get FFmpeg executable path - try local first, then system PATH"""
        # --- MODIFIKASI: Gunakan resource_path untuk FFmpeg ---
        if getattr(sys, 'frozen', False):
            exe_dir = sys._MEIPASS
            local_ffmpeg = os.path.join(exe_dir, 'ffmpeg.exe')
            local_ffprobe = os.path.join(exe_dir, 'ffprobe.exe')

            if os.path.exists(local_ffmpeg) and os.path.exists(local_ffprobe):
                return local_ffmpeg, local_ffprobe
        else:
            script_dir = os.path.dirname(os.path.abspath(__file__))
            local_ffmpeg = os.path.join(script_dir, 'ffmpeg.exe')
            local_ffprobe = os.path.join(script_dir, 'ffprobe.exe')

            if os.path.exists(local_ffmpeg) and os.path.exists(local_ffprobe):
                return local_ffmpeg, local_ffprobe

        return 'ffmpeg', 'ffprobe'

    def setup_styles(self):
        """Configure ttk styles for ttkbootstrap darkly theme"""
        # Get the built-in style
        self.style = ttk.Style()
        
        # Only configure specific custom styles that might be needed
        # The darkly theme already provides good defaults
        self.style.configure("Title.TLabel", font=('Segoe UI', 10, 'bold'))
        self.style.configure("Heading.TLabel", font=('Segoe UI', 9, 'bold'))
        self.style.configure("Info.TLabel", font=('Segoe UI', 8))
        self.style.configure("Accent.TButton", font=('Segoe UI', 9, 'bold'), padding=(10, 6))
        self.style.configure("Small.TButton", font=('Segoe UI', 8), padding=(6, 3))

    def _open_url(self, url):
        """Open a URL in the default web browser."""
        try:
            webbrowser.open_new(url)
        except Exception as e:
            self.log(f"Error opening URL {url}: {e}")
            messagebox.showerror("Error", f"Could not open URL. Please manually visit:\n{url}")

    def _on_tts_provider_change(self, event=None):
        """Show or hide provider-specific settings."""
        provider = self.tts_provider.get()
        if provider == 'gemini':
            self.elevenlabs_settings_frame.pack_forget()
            self.gemini_settings_frame.pack(fill='x', expand=True)
        else:  # elevenlabs
            self.gemini_settings_frame.pack_forget()
            self.elevenlabs_settings_frame.pack(fill='x', expand=True)

    def load_config(self):
        """Load config and migrate old format if necessary."""
        self.config = {
            "gemini_keys": [],
            "elevenlabs_keys": [],
            "output_folder": "",
            "voice_id": "HuK8QKF35exsCh2e7fLT",
            "last_used_voices": [],
            "language_preference": "auto",
            "gemini_voice_name": "Kore",
            "last_used_gemini_voices": [],
            "download_sequence": {"date": "", "number": 0}
        }
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r') as f:
                    loaded_config = json.load(f)

                for key_type in ["gemini_keys", "elevenlabs_keys"]:
                    migrated_keys = []
                    if key_type in loaded_config:
                        for key_item in loaded_config[key_type]:
                            if isinstance(key_item, str):
                                migrated_keys.append({"key": key_item, "cooldown_until": None})
                            elif isinstance(key_item, dict) and "key" in key_item:
                                migrated_keys.append(key_item)
                        loaded_config[key_type] = migrated_keys

                self.config.update(loaded_config)
                self.save_config()
            except (json.JSONDecodeError, TypeError):
                pass

    def save_config(self):
        with open(self.config_file, 'w') as f:
            json.dump(self.config, f, indent=4)

    def on_voice_history_selected(self, event=None):
        """Handle selection from the voice history combobox."""
        selection = self.voice_history_var.get()
        if not selection or "No recent" in selection:
            return

        self.voice_id.set(selection)
        self.log(f"Selected voice from history: {selection}")

    def refresh_voice_history_ui(self):
        """Populate the voice history combobox from config."""
        history = self.config.get("last_used_voices", [])
        if not history:
            self.voice_history_combo['values'] = ["No recent voices"]
            self.voice_history_var.set("No recent voices")
            return

        self.voice_history_combo['values'] = history
        self.voice_history_var.set(history[0])
        if history:
            self.voice_id.set(history[0])

    def save_voice_id(self, event=None):
        """Save voice ID to config when it changes."""
        self.config['voice_id'] = self.voice_id.get()
        self.save_config()

    def on_gemini_voice_history_selected(self, event=None):
        """Handle selection from the Gemini voice history combobox."""
        selection = self.gemini_voice_history_var.get()
        if not selection or "No recent" in selection:
            return
        self.gemini_voice_name.set(selection)
        self.log(f"Selected Gemini voice from history: {selection}")

    def refresh_gemini_voice_history_ui(self):
        """Populate the Gemini voice history combobox from config."""
        history = self.config.get("last_used_gemini_voices", [])
        if not history:
            self.gemini_voice_history_combo['values'] = ["No recent voices"]
            self.gemini_voice_history_var.set("No recent voices")
            return
        self.gemini_voice_history_combo['values'] = history
        self.gemini_voice_history_var.set(history[0])
        if history:
            self.gemini_voice_name.set(history[0])

    def save_gemini_voice_name(self, event=None):
        """Save Gemini voice name to config when it changes."""
        self.config['gemini_voice_name'] = self.gemini_voice_name.get()
        self.save_config()

    def setup_ui(self):
        """Setup the main UI dengan layout yang diperbaiki"""
        main_container = ttk.Frame(self.root)
        main_container.pack(fill='both', expand=True, padx=12, pady=12)

        self.notebook = ttk.Notebook(main_container)
        self.notebook.pack(fill='both', expand=True)

        main_frame = ttk.Frame(self.notebook)
        self.notebook.add(main_frame, text="🎵 Audio Pipeline")
        self.setup_main_tab(main_frame)

        extractor_frame = ttk.Frame(self.notebook)
        self.notebook.add(extractor_frame, text="🎹 Audio Extractor")
        self.setup_extractor_tab(extractor_frame)

        title_frame = ttk.Frame(self.notebook)
        self.notebook.add(title_frame, text="📝 Title Generator")
        self.setup_title_tab(title_frame)

        # (Auto-Caption tab removed; integrated into Pipeline)

        api_frame = ttk.Frame(self.notebook)
        self.notebook.add(api_frame, text="🔑 API Management")
        self.setup_api_tab(api_frame)

        downloader_frame = ttk.Frame(self.notebook)
        self.notebook.add(downloader_frame, text="🎬 Video Downloader")
        self.setup_downloader_tab(downloader_frame)
        
        # Ensure API tab is placed last (rightmost)
        try:
            self.notebook.forget(api_frame)
            self.notebook.add(api_frame, text="🔑 API Management")
        except Exception:
            pass

    def create_scrollable_tab(self, parent, setup_function):
        """Creates a scrollable tab using a canvas that properly resizes with the window."""
        canvas = tk.Canvas(parent, highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview, style="Vertical.TScrollbar")
        scrollable_frame = ttk.Frame(canvas)

        # Create a window in the canvas for the scrollable_frame
        frame_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")

        def on_frame_configure(event):
            # Update the scrollregion to encompass the inner frame
            canvas.configure(scrollregion=canvas.bbox("all"))

        def on_canvas_configure(event):
            # Resize the inner frame to match the canvas width
            canvas.itemconfig(frame_window, width=event.width)

        # Bind events
        scrollable_frame.bind("<Configure>", on_frame_configure)
        canvas.bind("<Configure>", on_canvas_configure)

        canvas.configure(yscrollcommand=scrollbar.set)

        # Populate the frame
        setup_function(scrollable_frame)

        # Pack everything
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Mouse wheel scrolling
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

    def setup_main_tab(self, parent):
        self.create_scrollable_tab(parent, self.setup_main_controls)

    def setup_extractor_tab(self, parent):
        self.create_scrollable_tab(parent, self.setup_extractor_controls)

    def setup_title_tab(self, parent):
        self.create_scrollable_tab(parent, self.setup_title_controls_enhanced)

    def setup_api_tab(self, parent):
        self.create_scrollable_tab(parent, self.setup_api_controls)

    def setup_downloader_tab(self, parent):
        self.create_scrollable_tab(parent, self.setup_downloader_controls)

    def setup_autocaption_tab(self, parent):
        self.create_scrollable_tab(parent, self.setup_autocaption_controls)

    def setup_autocaption_controls(self, parent):
        """UI for Post-VO Auto-Caption flow (scribe_v1 → words.json → ASS)."""
        CARD_PADDING = 12
        SECTION_SPACING = 10

        header_frame = ttk.Frame(parent)
        header_frame.pack(fill='x', pady=(5, SECTION_SPACING), padx=12)

        title_label = ttk.Label(header_frame, text="Auto-Caption (Post-VO)", style="Title.TLabel")
        title_label.pack(anchor='w')

        subtitle_label = ttk.Label(
            header_frame,
            text="Transcribe VO (scribe_v1 word-level) → words.json → ASS karaoke",
            style="Info.TLabel"
        )
        subtitle_label.pack(anchor='w', pady=(2, 0))

        # Input VO
        input_card = ttk.LabelFrame(parent, text="🎧 VO Audio", padding=CARD_PADDING)
        input_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        self.ac_audio_path = tk.StringVar()
        row = ttk.Frame(input_card)
        row.pack(fill='x')
        row.columnconfigure(0, weight=1)
        ttk.Entry(row, textvariable=self.ac_audio_path).grid(row=0, column=0, sticky='ew')
        ttk.Button(row, text="Browse", command=self.browse_ac_audio).grid(row=0, column=1, padx=(8, 0))

        # Output paths
        output_card = ttk.LabelFrame(parent, text="🗂 Outputs", padding=CARD_PADDING)
        output_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        self.ac_words_json = tk.StringVar()
        self.ac_ass_path = tk.StringVar()

        def add_path_row(parent, label, var, browse_cmd):
            fr = ttk.Frame(parent); fr.pack(fill='x', pady=2)
            ttk.Label(fr, text=label).pack(anchor='w')
            grid = ttk.Frame(fr); grid.pack(fill='x')
            grid.columnconfigure(0, weight=1)
            ttk.Entry(grid, textvariable=var).grid(row=0, column=0, sticky='ew')
            ttk.Button(grid, text="Browse", command=browse_cmd).grid(row=0, column=1, padx=(8, 0))

        add_path_row(output_card, "Words JSON (scribe)", self.ac_words_json, self.browse_ac_words_json_save)
        add_path_row(output_card, "ASS Output", self.ac_ass_path, self.browse_ac_ass_save)

        # Style options
        style_card = ttk.LabelFrame(parent, text="🖋 Style & Layout", padding=CARD_PADDING)
        style_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        self.ac_fontname = tk.StringVar(value="Montserrat")
        self.ac_fontsize = tk.IntVar(value=56)
        self.ac_playres_x = tk.IntVar(value=1080)
        self.ac_playres_y = tk.IntVar(value=1920)
        self.ac_max_chars = tk.IntVar(value=36)
        self.ac_gap_newline = tk.DoubleVar(value=0.45)
        self.ac_min_cs = tk.IntVar(value=1)

        grid = ttk.Frame(style_card); grid.pack(fill='x')
        for i in range(6):
            grid.columnconfigure(i, weight=1)

        ttk.Label(grid, text="Font").grid(row=0, column=0, sticky='w'); ttk.Entry(grid, textvariable=self.ac_fontname).grid(row=0, column=1, sticky='ew')
        ttk.Label(grid, text="Size").grid(row=0, column=2, sticky='w'); ttk.Entry(grid, textvariable=self.ac_fontsize).grid(row=0, column=3, sticky='ew')
        ttk.Label(grid, text="PlayResX").grid(row=1, column=0, sticky='w'); ttk.Entry(grid, textvariable=self.ac_playres_x).grid(row=1, column=1, sticky='ew')
        ttk.Label(grid, text="PlayResY").grid(row=1, column=2, sticky='w'); ttk.Entry(grid, textvariable=self.ac_playres_y).grid(row=1, column=3, sticky='ew')
        ttk.Label(grid, text="Max chars/line").grid(row=2, column=0, sticky='w'); ttk.Entry(grid, textvariable=self.ac_max_chars).grid(row=2, column=1, sticky='ew')
        ttk.Label(grid, text="Gap newline (s)").grid(row=2, column=2, sticky='w'); ttk.Entry(grid, textvariable=self.ac_gap_newline).grid(row=2, column=3, sticky='ew')
        ttk.Label(grid, text="Min {\\k} cs").grid(row=2, column=4, sticky='w'); ttk.Entry(grid, textvariable=self.ac_min_cs).grid(row=2, column=5, sticky='ew')

        # Actions
        actions = ttk.LabelFrame(parent, text="⚙️ Actions", padding=CARD_PADDING)
        actions.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        btn_row = ttk.Frame(actions); btn_row.pack(fill='x')
        ttk.Button(btn_row, text="Transcribe VO → ASS", command=self.start_autocaption_from_audio, style="Accent.TButton").pack(side='left')
        ttk.Button(btn_row, text="Convert JSON → ASS", command=self.start_convert_json_to_ass).pack(side='left', padx=(8,0))
        ttk.Button(btn_row, text="Burn ASS → Video", command=self.start_burn_ass_to_video).pack(side='left', padx=(8,0))

        # Status label
        self.ac_status = tk.StringVar(value="Ready")
        ttk.Label(parent, textvariable=self.ac_status, style="Info.TLabel").pack(anchor='w', padx=12, pady=(4, 0))

    # ---- Auto-Caption handlers ----
    def browse_ac_audio(self):
        filetypes = [("Audio", "*.mp3;*.wav;*.m4a;*.aac;*.flac;*.ogg"), ("All", "*.*")]
        fn = filedialog.askopenfilename(title="Select VO audio", filetypes=filetypes)
        if fn:
            self.ac_audio_path.set(fn)
            base = os.path.splitext(fn)[0]
            if not self.ac_words_json.get():
                self.ac_words_json.set(base + "_scribe_words.json")
            if not self.ac_ass_path.get():
                self.ac_ass_path.set(base + "_caption.ass")

    def browse_ac_words_json_save(self):
        fn = filedialog.asksaveasfilename(title="Save words.json", defaultextension=".json", filetypes=[("JSON", "*.json")])
        if fn:
            self.ac_words_json.set(fn)

    def browse_ac_ass_save(self):
        fn = filedialog.asksaveasfilename(title="Save caption.ass", defaultextension=".ass", filetypes=[("ASS", "*.ass")])
        if fn:
            self.ac_ass_path.set(fn)

    def start_autocaption_from_audio(self):
        audio = self.ac_audio_path.get().strip()
        if not audio or not os.path.exists(audio):
            messagebox.showerror("Error", "Please select a valid VO audio file.")
            return
        threading.Thread(target=self.autocaption_worker_from_audio, daemon=True).start()

    def start_convert_json_to_ass(self):
        threading.Thread(target=self.autocaption_worker_from_json, daemon=True).start()

    def start_burn_ass_to_video(self):
        ass_path = self.ac_ass_path.get().strip()
        if not ass_path or not os.path.exists(ass_path):
            messagebox.showerror("Error", "Please generate or select an ASS file first.")
            return
        infile = filedialog.askopenfilename(title="Select input video", filetypes=[("Videos", "*.mp4;*.mov;*.mkv;*.avi;*.webm"), ("All", "*.*")])
        if not infile:
            return
        outfile = filedialog.asksaveasfilename(title="Save output video", defaultextension=".mp4", filetypes=[("MP4", "*.mp4")])
        if not outfile:
            return
        threading.Thread(target=self.burn_ass_worker, args=(infile, ass_path, outfile), daemon=True).start()

    def burn_ass_worker(self, input_video, ass_path, output_video):
        try:
            self.ac_status.set("Burning ASS to video...")
            self.log("Starting FFmpeg burn with ASS filter...")
            ffmpeg_cmd, _ = self.get_ffmpeg_command()
            fontsdir = os.path.abspath(os.path.join(os.path.dirname(ass_path), '..', 'fonts'))
            cmd = [ffmpeg_cmd, '-y', '-i', input_video, '-vf', f"ass={ass_path}:fontsdir={fontsdir}", '-c:a', 'copy', output_video]
            subprocess.run(cmd, check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            self.log(f"✓ Burn complete: {output_video}")
            self.ac_status.set("Burn complete")
            messagebox.showinfo("Success", f"Video saved:\n{output_video}")
        except Exception as e:
            self.ac_status.set("Burn failed")
            self.log(f"Error burning ASS: {e}")
            messagebox.showerror("Error", f"FFmpeg burn failed:\n{e}")

    def autocaption_worker_from_audio(self):
        try:
            self.ac_status.set("Transcribing VO with ElevenLabs scribe_v1...")
            audio = self.ac_audio_path.get().strip()
            words_json = self.ac_words_json.get().strip()
            ass_out = self.ac_ass_path.get().strip()

            transcript = self.speech_to_text_get_words(audio)
            words = transcript.get('words', []) if transcript else []
            if not words:
                raise Exception("No word-level timestamps received from STT")

            if words_json:
                with open(words_json, 'w', encoding='utf-8') as f:
                    json.dump({'words': words}, f, ensure_ascii=False, indent=2)
                self.log(f"✓ Saved words JSON: {words_json}")

            self.ac_status.set("Converting words → ASS...")
            self.generate_ass_from_words(words, ass_out,
                                         self.ac_fontname.get(), int(self.ac_fontsize.get()),
                                         int(self.ac_playres_x.get()), int(self.ac_playres_y.get()),
                                         int(self.ac_max_chars.get()), float(self.ac_gap_newline.get()),
                                         int(self.ac_min_cs.get()))
            self.log(f"✓ ASS created: {ass_out}")
            self.ac_status.set("Completed")
            messagebox.showinfo("Success", f"Created ASS:\n{ass_out}")
        except Exception as e:
            self.ac_status.set("Failed")
            self.log(f"Auto-Caption error: {e}")
            messagebox.showerror("Error", f"Auto-Caption failed:\n{e}")

    def autocaption_worker_from_json(self):
        try:
            self.ac_status.set("Loading words.json and converting...")
            words_json = self.ac_words_json.get().strip()
            ass_out = self.ac_ass_path.get().strip()
            if not words_json or not os.path.exists(words_json):
                raise Exception("Select a valid words.json file")
            with open(words_json, 'r', encoding='utf-8') as f:
                data = json.load(f)
            words = data.get('words', data)
            if not isinstance(words, list):
                raise Exception("Invalid words.json format")
            self.generate_ass_from_words(words, ass_out,
                                         self.ac_fontname.get(), int(self.ac_fontsize.get()),
                                         int(self.ac_playres_x.get()), int(self.ac_playres_y.get()),
                                         int(self.ac_max_chars.get()), float(self.ac_gap_newline.get()),
                                         int(self.ac_min_cs.get()))
            self.log(f"✓ ASS created: {ass_out}")
            self.ac_status.set("Completed")
            messagebox.showinfo("Success", f"Created ASS:\n{ass_out}")
        except Exception as e:
            self.ac_status.set("Failed")
            self.log(f"Convert JSON→ASS error: {e}")
            messagebox.showerror("Error", f"Convert JSON→ASS failed:\n{e}")

    def setup_downloader_controls(self, parent):
        """Setup video downloader controls with multi-platform support"""
        CARD_PADDING = 12
        SECTION_SPACING = 10
        BUTTON_WIDTH = 80

        header_frame = ttk.Frame(parent)
        header_frame.pack(fill='x', pady=(5, SECTION_SPACING), padx=12)

        title_label = ttk.Label(header_frame, text="Multi-Platform Video Downloader", style="Title.TLabel")
        title_label.pack(anchor='w')

        subtitle_label = ttk.Label(header_frame, text="Support: YouTube, TikTok, Douyin, Instagram, Facebook, Twitter/X, and more!", style="Info.TLabel")
        subtitle_label.pack(anchor='w', pady=(2, 0))
        
        # Platform indicators
        platforms_frame = ttk.Frame(header_frame)
        platforms_frame.pack(anchor='w', pady=(4, 0))
        
        platform_icons = ["📺 YouTube", "🎵 TikTok", "🇨🇳 Douyin", "🔴 RedNote", "📷 Instagram", "📘 Facebook", "🐦 X"]
        for i, platform in enumerate(platform_icons):
            label = ttk.Label(platforms_frame, text=platform, font=('Segoe UI', 8))
            label.pack(side='left', padx=(0, 8) if i < len(platform_icons)-1 else (0, 0))

        # How to Use Guide - moved to top with language selection
        howto_card = ttk.LabelFrame(parent, text="📖 How to Use / Cara Penggunaan", padding=CARD_PADDING)
        howto_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)
        
        # Create expandable/collapsible how-to section
        self.howto_expanded = tk.BooleanVar(value=False)
        self.howto_language = tk.StringVar(value="en")
        
        # Header with toggle button and language selection
        howto_header = ttk.Frame(howto_card)
        howto_header.pack(fill='x')
        
        self.howto_toggle_btn = ttk.Button(howto_header, text="▶ Show Instructions / Tampilkan Panduan", 
                                           command=self.toggle_howto, style="Small.TButton")
        self.howto_toggle_btn.pack(side='left')
        
        # Language buttons
        lang_frame = ttk.Frame(howto_header)
        lang_frame.pack(side='right')
        ttk.Label(lang_frame, text="Language/Bahasa:").pack(side='left', padx=(10, 5))
        ttk.Radiobutton(lang_frame, text="English", variable=self.howto_language, value="en",
                       command=self.update_howto_language).pack(side='left')
        ttk.Radiobutton(lang_frame, text="Indonesia", variable=self.howto_language, value="id",
                       command=self.update_howto_language).pack(side='left', padx=(5, 0))
        
        # Content frame (initially hidden)
        self.howto_content = ttk.Frame(howto_card)
        
        # Create frame for text widget and scrollbar
        text_frame = ttk.Frame(self.howto_content)
        text_frame.pack(fill='both', expand=True, pady=(5, 0))
        
        # Create scrolled text widget for instructions
        self.howto_text = tk.Text(text_frame, wrap=tk.WORD, height=12, 
                                  font=('Segoe UI', 9), relief='flat',
                                  bg='#2b2b2b', fg='#ffffff',
                                  padx=10, pady=10)
        self.howto_text.pack(side='left', fill='both', expand=True)
        
        # Add scrollbar
        howto_scrollbar = ttk.Scrollbar(text_frame, orient='vertical', command=self.howto_text.yview)
        howto_scrollbar.pack(side='right', fill='y')
        self.howto_text.config(yscrollcommand=howto_scrollbar.set)
        
        # Configure text tags for styling
        self.howto_text.tag_config("heading", font=('Segoe UI', 9, 'bold'), foreground='#00d4ff')
        self.howto_text.tag_config("step", font=('Segoe UI', 9), foreground='#ffffff')
        self.howto_text.tag_config("platforms", font=('Segoe UI', 9), foreground='#90ee90')
        self.howto_text.tag_config("tip", font=('Segoe UI', 9), foreground='#ffeb3b')
        self.howto_text.tag_config("warning", font=('Segoe UI', 9), foreground='#ff9800')
        
        # Load initial language content
        self.update_howto_language()
        
        # Bind mouse wheel scrolling with improved handling
        def _on_howto_mousewheel(event):
            self.howto_text.yview_scroll(int(-1*(event.delta/120)*3), "units")
            return "break"
        
        self.howto_text.bind("<MouseWheel>", _on_howto_mousewheel)
        text_frame.bind("<MouseWheel>", _on_howto_mousewheel)
        
        # Add navigation frame with scroll buttons
        nav_frame = ttk.Frame(howto_card)
        nav_frame.pack(fill='x', pady=(5, 5))
        
        # Navigation buttons for quick scrolling
        ttk.Button(nav_frame, text="⬆ Top", command=lambda: self.scroll_howto('top'),
                  width=8, style="Small.TButton").pack(side='left', padx=(0, 5))
        ttk.Button(nav_frame, text="⬇ Bottom", command=lambda: self.scroll_howto('bottom'),
                  width=8, style="Small.TButton").pack(side='left', padx=(0, 10))
        
        # Separator
        ttk.Separator(nav_frame, orient='vertical').pack(side='left', fill='y', padx=(0, 10))
        
        # Quick reference buttons in the same nav frame
        ttk.Button(nav_frame, text="🌐 Supported Sites", 
                  command=self.show_supported_sites, style="Small.TButton").pack(side='left', padx=(0, 5))
        ttk.Button(nav_frame, text="🍪 Cookies Guide", 
                  command=self.setup_cookies_help, style="Small.TButton").pack(side='left', padx=(0, 5))
        ttk.Button(nav_frame, text="❓ Troubleshooting", 
                  command=self.show_troubleshooting, style="Small.TButton").pack(side='left')

        # Input Card
        input_card = ttk.LabelFrame(parent, text="🔗 Video URL", padding=CARD_PADDING)
        input_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        url_container = ttk.Frame(input_card)
        url_container.pack(fill='x')
        url_container.columnconfigure(0, weight=1)

        self.video_url = tk.StringVar()
        url_entry = ttk.Entry(url_container, textvariable=self.video_url, font=('Segoe UI', 9))
        url_entry.grid(row=0, column=0, sticky='ew')
        
        # Add URL paste and clear buttons
        btn_frame = ttk.Frame(url_container)
        btn_frame.grid(row=0, column=1, padx=(5, 0))
        ttk.Button(btn_frame, text="Paste", command=self.paste_url, width=6, style="Small.TButton").pack(side='left')
        ttk.Button(btn_frame, text="Clear", command=lambda: self.video_url.set(''), width=6, style="Small.TButton").pack(side='left', padx=(2, 0))

        # Resolution selector (fetch based on URL)
        quality_row = ttk.Frame(input_card)
        quality_row.pack(fill='x', pady=(8, 0))
        ttk.Label(quality_row, text="Resolution:").pack(side='left')
        self.download_resolution_var = tk.StringVar()
        self.download_resolution_combo = ttk.Combobox(quality_row, textvariable=self.download_resolution_var, state='readonly', width=10)
        self.download_resolution_combo.pack(side='left', padx=(8, 0))
        ttk.Button(quality_row, text="Fetch", command=self.fetch_download_formats, width=10, style="Small.TButton").pack(side='left', padx=(8,0))
        
        # Platform tips
        tips_frame = ttk.Frame(input_card)
        tips_frame.pack(fill='x', pady=(8, 0))
        self.platform_tip_var = tk.StringVar(value="💡 Paste video URL and click Fetch to detect platform")
        tip_label = ttk.Label(tips_frame, textvariable=self.platform_tip_var, font=('Segoe UI', 8), foreground='yellow')
        tip_label.pack(anchor='w')

        # Output Folder (independent for downloader)
        output_card = ttk.LabelFrame(parent, text="🗂 Output Folder", padding=CARD_PADDING)
        output_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        out_row = ttk.Frame(output_card)
        out_row.pack(fill='x')
        out_row.columnconfigure(0, weight=1)

        self.download_output_folder = tk.StringVar(value=self.config.get('download_output_folder', ''))
        ttk.Entry(out_row, textvariable=self.download_output_folder, font=('Segoe UI', 9)).grid(row=0, column=0, sticky='ew')
        ttk.Button(out_row, text="Select", command=self.browse_download_output_folder, width=10, style="Small.TButton").grid(row=0, column=1, padx=(8, 0))

        # Advanced Settings Card (Cookies for private content)
        advanced_card = ttk.LabelFrame(parent, text="🅰️ Advanced (Optional)", padding=CARD_PADDING)
        advanced_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)
        
        cookies_frame = ttk.Frame(advanced_card)
        cookies_frame.pack(fill='x')
        
        ttk.Label(cookies_frame, text="For private/login-required content:", font=('Segoe UI', 8)).pack(anchor='w')
        
        cookies_btn_frame = ttk.Frame(cookies_frame)
        cookies_btn_frame.pack(fill='x', pady=(4, 0))
        
        ttk.Button(cookies_btn_frame, text="🍪 Setup Cookies", command=self.setup_cookies_help, 
                  style="Small.TButton").pack(side='left', padx=(0, 5))
        ttk.Button(cookies_btn_frame, text="📁 Load Cookies File", command=self.load_cookies_file, 
                  style="Small.TButton").pack(side='left')
        
        self.cookies_status_var = tk.StringVar(value="No cookies loaded")
        ttk.Label(cookies_frame, textvariable=self.cookies_status_var, font=('Segoe UI', 8)).pack(anchor='w', pady=(4, 0))
        
        # Action Card
        action_card = ttk.LabelFrame(parent, text="🎬 Actions", padding=CARD_PADDING)
        action_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        action_container = ttk.Frame(action_card)
        action_container.pack(fill='x')
        action_container.columnconfigure(0, weight=1)

        self.download_btn = ttk.Button(action_container, text="⬇️ Download Video",
                                     command=self.start_video_download, style="Accent.TButton")
        self.download_btn.grid(row=0, column=0, sticky='ew')

        # Progress Section
        progress_section = ttk.Frame(action_card)
        progress_section.pack(fill='x', pady=(10, 0))

        self.download_progress = ttk.Progressbar(progress_section, mode='determinate')
        self.download_progress.pack(fill='x', pady=(0, 6))

        self.download_status_var = tk.StringVar(value="Ready to download")
        download_status_label = ttk.Label(progress_section, textvariable=self.download_status_var, style="Info.TLabel")
        download_status_label.pack(anchor='w')

        # Log Card
        log_card = ttk.LabelFrame(parent, text="📋 Download Log", padding=CARD_PADDING)
        log_card.pack(fill='both', expand=True, pady=(0, 5), padx=12)

        self.download_log_text = scrolledtext.ScrolledText(
            log_card, wrap=tk.WORD, height=6, font=('Consolas', 8),
            # Colors will be handled by ttkbootstrap theme
        )
        self.download_log_text.pack(fill='both', expand=True, pady=(0, 8))

        clear_download_log_btn = ttk.Button(log_card, text="Clear Log", command=self.clear_download_log, style="Small.TButton")
        clear_download_log_btn.pack(side='left')

    def clear_download_log(self):
        if hasattr(self, 'download_log_text') and self.download_log_text.winfo_exists():
            self.download_log_text.delete(1.0, tk.END)
    
    def paste_url(self):
        """Paste URL from clipboard"""
        try:
            clipboard_text = self.root.clipboard_get()
            self.video_url.set(clipboard_text)
            # Auto-detect platform when URL is pasted
            self.detect_platform_from_url(clipboard_text)
        except:
            pass
    
    def detect_platform_from_url(self, url):
        """Detect platform and show tips"""
        url_lower = url.lower()
        
        tips = {
            'tiktok': "🎵 TikTok detected - HD download available",
            'douyin': "🇨🇳 Douyin detected - Chinese TikTok, may be slower",
            'rednote': "🔴 RedNote/Xiaohongshu detected - Lifestyle content platform",
            'instagram': "📷 Instagram detected - Login may be required for private content",
            'facebook': "📘 Facebook detected - Most videos supported",
            'youtube': "📺 YouTube detected - Full quality options available",
            'twitter': "🐦 Twitter/X detected - Video download supported",
        }
        
        for platform, tip in tips.items():
            if platform in url_lower or (platform == 'twitter' and 'x.com' in url_lower):
                self.platform_tip_var.set(tip)
                return
        
        self.platform_tip_var.set("💡 Click Fetch to analyze video")
    
    def toggle_howto(self):
        """Toggle the How to Use section visibility"""
        if self.howto_expanded.get():
            # Hide content
            self.howto_content.pack_forget()
            self.howto_toggle_btn.config(text="▶ Show Instructions / Tampilkan Panduan")
            self.howto_expanded.set(False)
        else:
            # Show content
            self.howto_content.pack(fill='both', expand=True, pady=(5, 0))
            self.howto_toggle_btn.config(text="▼ Hide Instructions / Sembunyikan Panduan")
            self.howto_expanded.set(True)
            # Scroll to top when opened
            self.scroll_howto('top')
    
    def update_howto_language(self):
        """Update how-to content based on selected language"""
        if not hasattr(self, 'howto_text'):
            return
        
        # Clear current content
        self.howto_text.config(state='normal')
        self.howto_text.delete(1.0, tk.END)
        
        # Get content based on language
        if self.howto_language.get() == "id":
            # Indonesian content
            instructions = [
                ("🎯 Unduhan Dasar:", "normal"),
                ("1. Salin URL video dari platform yang didukung", "step"),
                ("2. Klik tombol 'Paste' atau tempel manual", "step"),
                ("3. Klik 'Fetch' untuk mendeteksi platform dan kualitas", "step"),
                ("4. Pilih resolusi (atau gunakan 'best' untuk kualitas terbaik)", "step"),
                ("5. Klik 'Download Video' untuk memulai", "step"),
                ("", "space"),
                ("📱 Platform yang Didukung:", "normal"),
                ("• YouTube, TikTok, Instagram, Facebook, Twitter/X", "platforms"),
                ("• Douyin (抖音), RedNote/Xiaohongshu (小红书)", "platforms"),
                ("• Vimeo, Dailymotion, Twitch, Reddit, Bilibili", "platforms"),
                ("", "space"),
                ("🔒 Untuk Konten Privat/Login:", "normal"),
                ("1. Instal ekstensi browser: 'Get cookies.txt LOCALLY'", "step"),
                ("2. Login ke platform di browser Anda", "step"),
                ("3. Ekspor cookies menggunakan ekstensi", "step"),
                ("4. Klik 'Load Cookies File' dan pilih file yang diekspor", "step"),
                ("5. Sekarang Anda bisa unduh konten privat yang bisa diakses", "step"),
                ("", "space"),
                ("💡 Tips:", "normal"),
                ("• Gunakan 'best' untuk pemilihan kualitas tertinggi otomatis", "tip"),
                ("• Unduhan disimpan dalam folder berdasarkan tanggal", "tip"),
                ("• Periksa log untuk progress dan error", "tip"),
                ("• Beberapa platform mungkin butuh cookies", "tip"),
                ("", "space"),
                ("📋 Penyangkalan:", "normal"),
                ("• Alat ini hanya untuk penggunaan edukatif dan pribadi", "warning"),
                ("• Pengguna bertanggung jawab mematuhi semua hukum", "warning"),
                ("• Hormati hak pembuat konten dan ketentuan platform", "warning"),
                ("• Hanya unduh konten yang Anda punya izin akses", "warning"),
                ("• Beberapa konten mungkin dibatasi wilayah atau butuh autentikasi", "warning"),
            ]
        else:
            # English content (default)
            instructions = [
                ("🎯 Basic Download:", "normal"),
                ("1. Copy video URL from any supported platform", "step"),
                ("2. Click 'Paste' button or paste manually", "step"),
                ("3. Click 'Fetch' to detect platform and get available qualities", "step"),
                ("4. Select desired resolution (or keep 'best' for highest quality)", "step"),
                ("5. Click 'Download Video' to start", "step"),
                ("", "space"),
                ("📱 Supported Platforms:", "normal"),
                ("• YouTube, TikTok, Instagram, Facebook, Twitter/X", "platforms"),
                ("• Douyin (抖音), RedNote/Xiaohongshu (小红书)", "platforms"),
                ("• Vimeo, Dailymotion, Twitch, Reddit, Bilibili", "platforms"),
                ("", "space"),
                ("🔒 For Private/Login Content:", "normal"),
                ("1. Install browser extension: 'Get cookies.txt LOCALLY'", "step"),
                ("2. Login to the platform in your browser", "step"),
                ("3. Export cookies using the extension", "step"),
                ("4. Click 'Load Cookies File' and select the exported file", "step"),
                ("5. Now you can download private content you have access to", "step"),
                ("", "space"),
                ("💡 Tips:", "normal"),
                ("• Use 'best' for automatic highest quality selection", "tip"),
                ("• Downloads are saved in dated folders for organization", "tip"),
                ("• Check the log for detailed progress and any errors", "tip"),
                ("• Some platforms may require cookies for better success rate", "tip"),
                ("", "space"),
                ("📋 Disclaimer:", "normal"),
                ("• This tool is for educational and personal use only", "warning"),
                ("• Users are responsible for complying with all applicable laws", "warning"),
                ("• Respect content creators' rights and platform terms of service", "warning"),
                ("• Only download content you have permission to access and use", "warning"),
                ("• Some content may be region-restricted or require authentication", "warning"),
            ]
        
        # Add instructions with formatting
        for text, style in instructions:
            if style == "normal":
                self.howto_text.insert(tk.END, text + "\n", "heading")
            elif style == "step":
                self.howto_text.insert(tk.END, "   " + text + "\n", "step")
            elif style == "platforms":
                self.howto_text.insert(tk.END, "   " + text + "\n", "platforms")
            elif style == "tip":
                self.howto_text.insert(tk.END, "   " + text + "\n", "tip")
            elif style == "warning":
                self.howto_text.insert(tk.END, "   " + text + "\n", "warning")
            elif style == "space":
                self.howto_text.insert(tk.END, "\n", "normal")
        
        # Make read-only again
        self.howto_text.config(state='disabled')
    
    def toggle_pipeline_tutorial(self):
        """Toggle the Audio Pipeline tutorial visibility"""
        if self.pipeline_tutorial_expanded.get():
            # Hide content
            self.pipeline_tutorial_content.pack_forget()
            self.pipeline_tutorial_btn.config(text="▶ Show Tutorial / Tampilkan Panduan")
            self.pipeline_tutorial_expanded.set(False)
        else:
            # Show content
            self.pipeline_tutorial_content.pack(fill='both', expand=True, pady=(5, 0))
            self.pipeline_tutorial_btn.config(text="▼ Hide Tutorial / Sembunyikan Panduan")
            self.pipeline_tutorial_expanded.set(True)
    
    def update_pipeline_tutorial_language(self):
        """Update Pipeline tutorial content based on selected language"""
        if not hasattr(self, 'pipeline_tutorial_text'):
            return
        
        # Clear current content
        self.pipeline_tutorial_text.config(state='normal')
        self.pipeline_tutorial_text.delete(1.0, tk.END)
        
        # Get content based on language
        if self.pipeline_tutorial_language.get() == "id":
            # Indonesian content
            tutorial_content = [
                ("🎯 RINGKASAN", "heading"),
                ("Audio Pipeline mengubah rekaman suara Anda melalui 3 langkah otomatis:", "normal"),
                ("   1. Speech-to-Text: Mengubah audio menjadi teks transkrip", "step"),
                ("   2. Perbaikan AI: Memperbaiki tata bahasa, kejelasan, dan alur", "step"),
                ("   3. Text-to-Speech: Menghasilkan audio baru dengan suara profesional", "step"),
                ("", "space"),
                
                ("📋 PANDUAN LANGKAH DEMI LANGKAH", "heading"),
                ("", "space"),
                ("Langkah 1: Siapkan File Audio Anda", "subheading"),
                ("   • Pilih rekaman suara apa pun yang Anda miliki", "tip"),
                ("   • Kualitas audio tidak perlu sempurna", "tip"),
                ("   • AI akan meningkatkan kejelasan dan menghilangkan kata pengisi", "tip"),
                ("   • Format yang didukung: MP3, WAV, M4A, AAC, FLAC, OGG", "tip"),
                ("   • Tanpa batas durasi - proses audio dengan panjang apa pun", "tip"),
                ("   • File besar didukung - tanpa batasan ukuran", "tip"),
                ("", "space"),
                
                ("Langkah 2: Konfigurasi Pengaturan", "subheading"),
                ("   • Bahasa: Pilih 'auto' untuk deteksi otomatis", "step"),
                ("   • Provider TTS: ElevenLabs (realistis) atau Gemini (cepat)", "step"),
                ("   • ID/Nama Suara: Pilih karakter suara yang Anda inginkan", "step"),
                ("   • Folder Output: Tempat menyimpan audio yang diproses", "step"),
                ("", "space"),
                
                ("Langkah 3: Proses Audio Anda", "subheading"),
                ("   1. Klik 'Browse' dan pilih file audio Anda", "step"),
                ("   2. Verifikasi pengaturan sudah benar", "step"),
                ("   3. Klik '▶️ Start Processing'", "step"),
                ("   4. Tunggu hingga 3 langkah selesai (2-5 menit)", "step"),
                ("   5. Temukan output di folder yang dipilih", "step"),
                ("", "space"),
                
                ("🎤 OPSI SUARA", "heading"),
                ("", "space"),
                ("Suara ElevenLabs:", "subheading"),
                ("   • Kualitas premium, sangat realistis", "tip"),
                ("   • Beberapa karakter suara tersedia", "tip"),
                ("   • Default: HuK8QKF35exsCh2e7fLT (pria profesional)", "tip"),
                ("   • Temukan lebih banyak suara di elevenlabs.io/voice-library", "tip"),
                ("", "space"),
                
                ("Suara Gemini:", "subheading"),
                ("   • Pemrosesan cepat, kualitas bagus", "tip"),
                ("   • Nama suara: Kore, Puck, Charon, Kira, dll.", "tip"),
                ("   • Mendukung beberapa bahasa", "tip"),
                ("", "space"),
                
                ("⚙️ FITUR LANJUTAN", "heading"),
                ("", "space"),
                ("Pencocokan Tempo:", "subheading"),
                ("   • Secara otomatis menyesuaikan kecepatan untuk mencocokkan durasi asli", "normal"),
                ("   • Aktifkan 'Remove silence' untuk pencocokan yang lebih baik", "tip"),
                ("   • Ambang keheningan: -40dB (sesuaikan jika perlu)", "tip"),
                ("", "space"),
                
                ("Pembuatan Caption Otomatis:", "subheading"),
                ("   • Membuat file subtitle (.ASS) dari audio final", "normal"),
                ("   • Sempurna untuk video media sosial", "tip"),
                ("   • Penyorotan kata gaya karaoke", "tip"),
                ("", "space"),
                
                ("💡 TIPS PRO", "heading"),
                ("   • Bicara dengan jelas tapi jangan khawatir tentang 'um' dan jeda", "tip"),
                ("   • AI akan memperbaiki tata bahasa, menambah tanda baca, meningkatkan alur", "tip"),
                ("   • Tes dengan klip pendek dulu untuk menemukan suara favorit Anda", "tip"),
                ("   • Simpan Voice ID dari suara yang Anda suka untuk akses cepat", "tip"),
                ("   • Periksa log untuk informasi progress terperinci", "tip"),
                ("", "space"),
                
                ("⚠️ PEMECAHAN MASALAH", "heading"),
                ("   • Error API Key: Tambahkan key di tab API Management", "warning"),
                ("   • Pemrosesan Gagal: Periksa durasi audio", "warning"),
                ("   • Tidak Ada Output: Verifikasi izin folder output", "warning"),
                ("   • Pemrosesan Lambat: Normal untuk file panjang (2-5 menit)", "warning"),
                ("   • Rate Limit: Tunggu atau tambahkan lebih banyak API key", "warning"),
                ("", "space"),
                
                ("📊 FILE OUTPUT", "heading"),
                ("Setelah pemrosesan, Anda akan mendapatkan:", "normal"),
                ("   • _transcript.srt - Ucapan asli sebagai teks", "step"),
                ("   • _rephrased.srt - Teks yang diperbaiki AI", "step"),
                ("   • _tts.mp3 - Audio profesional final", "step"),
                ("   • _caption.ass - File subtitle (jika diaktifkan)", "step"),
            ]
        else:
            # English content (default)
            tutorial_content = [
                ("🎯 OVERVIEW", "heading"),
                ("The Audio Pipeline transforms your voice recordings through 3 automatic steps:", "normal"),
                ("   1. Speech-to-Text: Converts your audio to text transcript", "step"),
                ("   2. AI Rephrasing: Improves grammar, clarity, and flow", "step"),
                ("   3. Text-to-Speech: Generates new audio with professional voice", "step"),
                ("", "space"),
                
                ("📋 STEP-BY-STEP GUIDE", "heading"),
                ("", "space"),
                ("Step 1: Prepare Your Audio File", "subheading"),
                ("   • Select any voice recording you have", "tip"),
                ("   • Audio quality doesn't need to be perfect", "tip"),
                ("   • AI will improve clarity and remove filler words", "tip"),
                ("   • Supported formats: MP3, WAV, M4A, AAC, FLAC, OGG", "tip"),
                ("   • No duration limit - process any length audio", "tip"),
                ("   • Large files supported - no size restrictions", "tip"),
                ("", "space"),
                
                ("Step 2: Configure Settings", "subheading"),
                ("   • Language: Choose 'auto' for automatic detection", "step"),
                ("   • TTS Provider: ElevenLabs (realistic) or Gemini (fast)", "step"),
                ("   • Voice ID/Name: Select voice character you want", "step"),
                ("   • Output Folder: Where to save processed audio", "step"),
                ("", "space"),
                
                ("Step 3: Process Your Audio", "subheading"),
                ("   1. Click 'Browse' and select your audio file", "step"),
                ("   2. Verify settings are correct", "step"),
                ("   3. Click '▶️ Start Processing'", "step"),
                ("   4. Wait for all 3 steps to complete (2-5 minutes)", "step"),
                ("   5. Find output in your selected folder", "step"),
                ("", "space"),
                
                ("🎤 VOICE OPTIONS", "heading"),
                ("", "space"),
                ("ElevenLabs Voices:", "subheading"),
                ("   • Premium quality, very realistic", "tip"),
                ("   • Multiple voice characters available", "tip"),
                ("   • Default: HuK8QKF35exsCh2e7fLT (professional male)", "tip"),
                ("   • Find more voices at elevenlabs.io/voice-library", "tip"),
                ("", "space"),
                
                ("Gemini Voices:", "subheading"),
                ("   • Fast processing, good quality", "tip"),
                ("   • Voice names: Kore, Puck, Charon, Kira, etc.", "tip"),
                ("   • Supports multiple languages", "tip"),
                ("", "space"),
                
                ("⚙️ ADVANCED FEATURES", "heading"),
                ("", "space"),
                ("Tempo Matching:", "subheading"),
                ("   • Automatically adjusts speed to match original duration", "normal"),
                ("   • Enable 'Remove silence' for better matching", "tip"),
                ("   • Silence threshold: -40dB (adjust if needed)", "tip"),
                ("", "space"),
                
                ("Auto-Caption Generation:", "subheading"),
                ("   • Creates subtitle file (.ASS) from final audio", "normal"),
                ("   • Perfect for social media videos", "tip"),
                ("   • Karaoke-style word highlighting", "tip"),
                ("", "space"),
                
                ("💡 PRO TIPS", "heading"),
                ("   • Speak clearly but don't worry about 'ums' and pauses", "tip"),
                ("   • AI will fix grammar, add punctuation, improve flow", "tip"),
                ("   • Test with short clips first to find your favorite voice", "tip"),
                ("   • Save Voice IDs of voices you like for quick access", "tip"),
                ("   • Check the log for detailed progress information", "tip"),
                ("", "space"),
                
                ("⚠️ TROUBLESHOOTING", "heading"),
                ("   • API Key Error: Add keys in API Management tab", "warning"),
                ("   • Processing Failed: Check audio duration", "warning"),
                ("   • No Output: Verify output folder permissions", "warning"),
                ("   • Slow Processing: Normal for longer files (2-5 min)", "warning"),
                ("   • Rate Limit: Wait or add more API keys", "warning"),
                ("", "space"),
                
                ("📊 OUTPUT FILES", "heading"),
                ("After processing, you'll get:", "normal"),
                ("   • _transcript.srt - Original speech as text", "step"),
                ("   • _rephrased.srt - AI-improved text", "step"),
                ("   • _tts.mp3 - Final professional audio", "step"),
                ("   • _caption.ass - Subtitle file (if enabled)", "step"),
            ]
        
        # Insert content with formatting
        for text, style in tutorial_content:
            if style == "heading":
                self.pipeline_tutorial_text.insert(tk.END, text + "\n", "heading")
            elif style == "subheading":
                self.pipeline_tutorial_text.insert(tk.END, text + "\n", "subheading")
            elif style == "normal":
                self.pipeline_tutorial_text.insert(tk.END, text + "\n", "normal")
            elif style == "step":
                self.pipeline_tutorial_text.insert(tk.END, text + "\n", "step")
            elif style == "tip":
                self.pipeline_tutorial_text.insert(tk.END, text + "\n", "tip")
            elif style == "warning":
                self.pipeline_tutorial_text.insert(tk.END, text + "\n", "warning")
            elif style == "space":
                self.pipeline_tutorial_text.insert(tk.END, "\n", "normal")
        
        # Make read-only again
        self.pipeline_tutorial_text.config(state='disabled')
    
    def show_pipeline_example(self):
        """Show example workflow for Audio Pipeline"""
        example_text = """AUDIO PIPELINE EXAMPLE WORKFLOW:

1. YOUR ORIGINAL AUDIO:
   - Any voice recording you already have
   - Example content: "Um, so basically, I wanted to, uh, talk about our new product launch.
                       It's gonna be, like, really exciting and stuff."

2. AFTER AI PROCESSING:
   - Transcript: "I wanted to discuss our new product launch. 
                  It will be truly exciting."
   - Voice: Professional, clear, no hesitations
   - Duration: Matched to original timing

3. USE CASES:
   • Podcast intros/outros
   • YouTube voiceovers
   • Course narration
   • Social media content
   • Professional presentations

4. SAMPLE WORKFLOW:
   Input: rough_recording.mp3 (2 min)
   Output: 
   - rough_recording_transcript.srt (original text)
   - rough_recording_rephrased.srt (improved text)
   - rough_recording_tts.mp3 (professional audio)
   - rough_recording_caption.ass (for video editing)

5. TIME ESTIMATE:
   - 30 sec audio: ~1 minute processing
   - 2 min audio: ~3 minutes processing
   - 5 min audio: ~5 minutes processing

TIP: Start with a 30-second test to verify everything works!"""
        
        messagebox.showinfo("📺 Example Workflow", example_text)
    
    def toggle_api_tutorial(self):
        """Toggle the API tutorial visibility"""
        if self.api_tutorial_expanded.get():
            # Hide content
            self.api_tutorial_content.pack_forget()
            self.api_tutorial_btn.config(text="▶ Show Complete Guide / Tampilkan Panduan")
            self.api_tutorial_expanded.set(False)
        else:
            # Show content
            self.api_tutorial_content.pack(fill='both', expand=True, pady=(5, 0))
            self.api_tutorial_btn.config(text="▼ Hide Complete Guide / Sembunyikan Panduan")
            self.api_tutorial_expanded.set(True)
    
    def update_api_tutorial_language(self):
        """Update API tutorial content based on selected language"""
        if not hasattr(self, 'api_tutorial_text'):
            return
        
        # Clear current content  
        self.api_tutorial_text.config(state='normal')
        self.api_tutorial_text.delete(1.0, tk.END)
        
        # Get content based on language
        if self.api_tutorial_language.get() == "id":
            # Indonesian content
            api_tutorial = [
                ("🎯 MENGAPA ANDA BUTUH API KEYS", "heading"),
                ("API keys memungkinkan aplikasi ini menggunakan layanan AI untuk:", "normal"),
                ("   • Speech-to-Text (mengubah audio menjadi teks)", "step"),
                ("   • Perbaikan Teks AI (memperbaiki tata bahasa, kejelasan)", "step"),  
                ("   • Text-to-Speech (menghasilkan suara profesional)", "step"),
                ("   • Pembuatan Judul (membuat judul menarik)", "step"),
                ("", "space"),
                
                ("🤖 GEMINI API (Google AI)", "heading"),
                ("", "space"),
                ("Apa yang dilakukan:", "subheading"),
                ("   • Mentranskrip ucapan ke teks", "normal"),
                ("   • Memperbaiki dan menyusun ulang teks", "normal"),
                ("   • Menghasilkan judul dan subjudul", "normal"),
                ("   • Tier GRATIS: 1,500 permintaan/hari", "tip"),
                ("", "space"),
                
                ("Cara mendapatkan Gemini API Key:", "subheading"),
                ("   1. Buka: aistudio.google.com", "step"),
                ("   2. Masuk dengan akun Google", "step"),
                ("   3. Klik tombol 'Get API Key'", "step"),
                ("   4. Pilih 'Create API key in new project'", "step"),
                ("   5. Salin key yang dihasilkan (mulai dengan 'AIza...')", "step"),
                ("   6. Tempel di sini dan klik 'Add Key'", "step"),
                ("", "space"),
                
                ("🎤 ELEVENLABS API", "heading"),
                ("", "space"),
                ("Apa yang dilakukan:", "subheading"),
                ("   • Membuat suara AI realistis", "normal"),
                ("   • Berbagai karakter suara", "normal"),
                ("   • Mendukung 29+ bahasa", "normal"),
                ("   • Tier GRATIS: 10,000 karakter/bulan", "tip"),
                ("", "space"),
                
                ("Cara mendapatkan ElevenLabs API Key:", "subheading"),
                ("   1. Buka: elevenlabs.io", "step"),
                ("   2. Klik 'Sign Up' (akun gratis)", "step"),
                ("   3. Verifikasi email Anda", "step"),
                ("   4. Buka Profile Settings (klik avatar)", "step"),
                ("   5. Temukan bagian 'API Key'", "step"),
                ("   6. Klik ikon mata untuk menampilkan key", "step"),
                ("   7. Salin dan tempel di sini", "step"),
                ("", "space"),
                
                ("🔑 MENGELOLA BEBERAPA KEY", "heading"),
                ("", "space"),
                ("Mengapa gunakan beberapa key?", "subheading"),
                ("   • Failover otomatis saat limit tercapai", "tip"),
                ("   • Meningkatkan kuota harian/bulanan", "tip"),
                ("   • Cadangan jika satu key bermasalah", "tip"),
                ("", "space"),
                
                ("⚠️ PEMECAHAN MASALAH", "heading"),
                ("", "space"),
                ("Error 'Invalid API Key':", "warning"),
                ("   • Periksa spasi tambahan saat menyalin", "normal"),
                ("   • Pastikan key lengkap (tidak terpotong)", "normal"),
                ("", "space"),
                
                ("'Rate Limit Exceeded':", "warning"),
                ("   • Tambah API key lain", "normal"),
                ("   • Tunggu reset harian (tengah malam PST)", "normal"),
                ("", "space"),
            ]
        else:
            # English content (default)
            api_tutorial = [
                ("🎯 WHY YOU NEED API KEYS", "heading"),
                ("API keys allow this app to use AI services for:", "normal"),
                ("   • Speech-to-Text (converting audio to text)", "step"),
                ("   • AI Text Improvement (fixing grammar, clarity)", "step"),  
                ("   • Text-to-Speech (generating professional voice)", "step"),
                ("   • Title Generation (creating catchy titles)", "step"),
                ("", "space"),
                
                ("🤖 GEMINI API (Google AI)", "heading"),
                ("", "space"),
                ("What it does:", "subheading"),
                ("   • Transcribes speech to text", "normal"),
                ("   • Improves and rephrases text", "normal"),
                ("   • Generates titles and subtitles", "normal"),
                ("   • FREE tier: 1,500 requests/day", "tip"),
                ("", "space"),
                
                ("How to get Gemini API Key:", "subheading"),
                ("   1. Go to: aistudio.google.com", "step"),
                ("   2. Sign in with Google account", "step"),
                ("   3. Click 'Get API Key' button", "step"),
                ("   4. Select 'Create API key in new project'", "step"),
                ("   5. Copy the generated key (starts with 'AIza...')", "step"),
                ("   6. Paste it here and click 'Add Key'", "step"),
                ("", "space"),
                
                ("🎤 ELEVENLABS API", "heading"),
                ("", "space"),
                ("What it does:", "subheading"),
                ("   • Creates realistic AI voices", "normal"),
                ("   • Multiple voice characters", "normal"),
                ("   • Supports 29+ languages", "normal"),
                ("   • FREE tier: 10,000 characters/month", "tip"),
                ("", "space"),
                
                ("How to get ElevenLabs API Key:", "subheading"),
                ("   1. Go to: elevenlabs.io", "step"),
                ("   2. Click 'Sign Up' (free account)", "step"),
                ("   3. Verify your email", "step"),
                ("   4. Go to Profile Settings (click avatar)", "step"),
                ("   5. Find 'API Key' section", "step"),
                ("   6. Click eye icon to reveal key", "step"),
                ("   7. Copy and paste it here", "step"),
                ("", "space"),
                
                ("🔑 MANAGING MULTIPLE KEYS", "heading"),
                ("", "space"),
                ("Why use multiple keys?", "subheading"),
                ("   • Automatic failover when limits reached", "tip"),
                ("   • Increased daily/monthly quotas", "tip"),
                ("   • Backup if one key has issues", "tip"),
                ("", "space"),
                
                ("⚠️ TROUBLESHOOTING", "heading"),
                ("", "space"),
                ("'Invalid API Key' Error:", "warning"),
                ("   • Check for extra spaces when copying", "normal"),
                ("   • Make sure key is complete (not cut off)", "normal"),
                ("", "space"),
                
                ("'Rate Limit Exceeded':", "warning"),
                ("   • Add more API keys", "normal"),
                ("   • Wait for daily reset (midnight PST)", "normal"),
                ("", "space"),
            ]
        
        # Insert content with formatting
        for text, style in api_tutorial:
            if style == "heading":
                self.api_tutorial_text.insert(tk.END, text + "\n", "heading")
            elif style == "subheading":
                self.api_tutorial_text.insert(tk.END, text + "\n", "subheading")
            elif style == "normal":
                self.api_tutorial_text.insert(tk.END, text + "\n", "normal")
            elif style == "step":
                self.api_tutorial_text.insert(tk.END, text + "\n", "step")
            elif style == "tip":
                self.api_tutorial_text.insert(tk.END, text + "\n", "tip")
            elif style == "warning":
                self.api_tutorial_text.insert(tk.END, text + "\n", "warning")
            elif style == "space":
                self.api_tutorial_text.insert(tk.END, "\n", "normal")
        
        # Make read-only again
        self.api_tutorial_text.config(state='disabled')
    
    def check_all_keys_status(self):
        """Check and display status of all API keys"""
        try:
            status_text = "API KEY STATUS REPORT:\n\n"
            
            # Check Gemini keys
            status_text += "🤖 GEMINI KEYS:\n"
            gemini_keys = self.config.get('gemini_keys', [])
            if not gemini_keys:
                status_text += "   No keys configured\n"
            else:
                available_count = 0
                for key_info in gemini_keys:
                    try:
                        key = key_info.get('key', '') if isinstance(key_info, dict) else str(key_info)
                        masked = key[:10] + "..." + key[-4:] if len(key) > 14 else key
                        
                        if isinstance(key_info, dict) and 'cooldown_until' in key_info:
                            cooldown_str = key_info['cooldown_until']
                            if cooldown_str and isinstance(cooldown_str, str):
                                try:
                                    cooldown = datetime.fromisoformat(cooldown_str)
                                    if cooldown > datetime.now():
                                        days_left = (cooldown - datetime.now()).days
                                        status_text += f"   • {masked}: ON COOLDOWN ({days_left} days left)\n"
                                    else:
                                        status_text += f"   • {masked}: AVAILABLE ✅\n"
                                        available_count += 1
                                except (ValueError, TypeError):
                                    # If date parsing fails, consider it available
                                    status_text += f"   • {masked}: AVAILABLE ✅\n"
                                    available_count += 1
                            else:
                                status_text += f"   • {masked}: AVAILABLE ✅\n"
                                available_count += 1
                        else:
                            status_text += f"   • {masked}: AVAILABLE ✅\n"
                            available_count += 1
                    except Exception as e:
                        # If any error with this key, skip it
                        continue
                
                status_text += f"   Total: {len(gemini_keys)} keys, {available_count} available\n"
            
            status_text += "\n🎤 ELEVENLABS KEYS:\n"
            elevenlabs_keys = self.config.get('elevenlabs_keys', [])
            if not elevenlabs_keys:
                status_text += "   No keys configured\n"
            else:
                available_count = 0
                for key_info in elevenlabs_keys:
                    try:
                        key = key_info.get('key', '') if isinstance(key_info, dict) else str(key_info)
                        masked = key[:10] + "..." + key[-4:] if len(key) > 14 else key
                        
                        if isinstance(key_info, dict) and 'cooldown_until' in key_info:
                            cooldown_str = key_info['cooldown_until']
                            if cooldown_str and isinstance(cooldown_str, str):
                                try:
                                    cooldown = datetime.fromisoformat(cooldown_str)
                                    if cooldown > datetime.now():
                                        days_left = (cooldown - datetime.now()).days
                                        status_text += f"   • {masked}: ON COOLDOWN ({days_left} days left)\n"
                                    else:
                                        status_text += f"   • {masked}: AVAILABLE ✅\n"
                                        available_count += 1
                                except (ValueError, TypeError):
                                    # If date parsing fails, consider it available
                                    status_text += f"   • {masked}: AVAILABLE ✅\n"
                                    available_count += 1
                            else:
                                status_text += f"   • {masked}: AVAILABLE ✅\n"
                                available_count += 1
                        else:
                            status_text += f"   • {masked}: AVAILABLE ✅\n"
                            available_count += 1
                    except Exception as e:
                        # If any error with this key, skip it
                        continue
                
                status_text += f"   Total: {len(elevenlabs_keys)} keys, {available_count} available\n"
            
            status_text += "\n💡 TIPS:\n"
            status_text += "   • Keys on cooldown reactivate after 30 days\n"
            status_text += "   • Add multiple keys for automatic failover\n"
            status_text += "   • Free tier limits reset daily (Gemini) or monthly (ElevenLabs)\n"
            
            messagebox.showinfo("🔄 API Key Status", status_text)
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to check key status: {str(e)}")
    
    def scroll_howto(self, direction):
        """Scroll the How to Use text widget"""
        if hasattr(self, 'howto_text'):
            if direction == 'top':
                self.howto_text.see('1.0')
            elif direction == 'bottom':
                self.howto_text.see('end')
    
    
    def show_supported_sites(self):
        """Show dialog with all supported sites"""
        sites_text = """📱 SUPPORTED PLATFORMS:

🌍 International:
• YouTube - Videos, playlists, live streams
• Instagram - Posts, Reels, IGTV, Stories (with login)
• Facebook - Videos, live streams
• Twitter/X - Tweet videos, Spaces
• TikTok - Videos (with watermark)
• Vimeo - Public and private videos
• Dailymotion - All video formats
• Twitch - VODs, clips, highlights
• Reddit - Video posts with audio

🇨🇳 Chinese Platforms:
• Douyin (抖音) - Chinese TikTok
• RedNote/Xiaohongshu (小红书) - Lifestyle videos
• Bilibili (哔哩哔哩) - Anime, gaming, vlogs

🎵 Music/Audio:
• SoundCloud - Tracks, playlists
• Mixcloud - DJ mixes, radio shows
• Bandcamp - Albums, tracks

📺 Others:
• 9GAG - Funny videos
• Rumble - Alternative video platform
• Odysee - Decentralized videos
• Streamable - Short video clips
• Gfycat - GIFs with sound
• And 1000+ more sites!

Note: Some platforms may require cookies for private content."""
        
        messagebox.showinfo("Supported Sites", sites_text)
    
    def show_troubleshooting(self):
        """Show troubleshooting guide"""
        trouble_text = """🔧 TROUBLESHOOTING GUIDE:

❌ 'Failed to fetch formats':
• Check if URL is valid and complete
• Update yt-dlp: pip install -U yt-dlp
• Try again later (platform may be down)
• Use cookies if content is private

❌ 'Download failed':
• Check internet connection
• Verify you have enough disk space
• Try a different quality/resolution
• Platform may have changed - update yt-dlp

❌ 'Login required' or '403 Forbidden':
• Content is private/restricted
• Export cookies from your browser
• Load cookies file in the app
• Make sure you're logged in when exporting

🐢 Slow downloads:
• Some platforms throttle speeds
• Try downloading at different times
• Use 'best' instead of specific quality
• Consider using a VPN

📁 Can't find downloaded files:
• Check the output folder setting
• Look for dated folders (YYYY-MM-DD-N)
• Files are named by video title

🔄 Platform-specific issues:
• TikTok: Watermarks are normal
• Instagram: Most content needs cookies
• RedNote: May need Chinese IP
• Facebook: Some videos are protected

💡 General tips:
• Keep yt-dlp updated regularly
• Clear cookies and re-export if they expire
• Check the log for detailed error messages
• Some content may be region-locked

Still having issues? Check the log for details!"""
        
        messagebox.showinfo("Troubleshooting Guide", trouble_text)
    
    def setup_cookies_help(self):
        """Show help dialog for setting up cookies"""
        help_text = """🍪 COOKIES SETUP GUIDE:

📌 Why use cookies?
• Access private/login-required content
• Download from accounts you follow
• Better success rate on some platforms
• Bypass age restrictions

🔧 How to export cookies:

1️⃣ Install browser extension:
   📍 Chrome: 'Get cookies.txt LOCALLY'
   📍 Firefox: 'cookies.txt'
   📍 Edge: 'Export Cookies'

2️⃣ Login to the platform:
   • Instagram, Facebook, Twitter, etc.
   • Make sure 'Remember me' is checked

3️⃣ Export cookies:
   • Click extension icon
   • Choose 'Export as Netscape'
   • Save the .txt file

4️⃣ Name your cookies file:
   • instagram_cookies.txt
   • facebook_cookies.txt
   • tiktok_cookies.txt
   • douyin_cookies.txt
   • rednote_cookies.txt
   • twitter_cookies.txt

5️⃣ Load in app:
   • Click 'Load Cookies File'
   • Select your cookies file
   • Status will show '✅ Platform cookies loaded'

⚠️ Important:
• Cookies expire - re-export if downloads fail
• Keep cookies files private (they contain login info)
• Only works for content you have access to
• Some platforms detect and block cookie usage

💡 Pro tips:
• Use separate browser profiles for exporting
• Export cookies right before downloading
• Clear browser cache if export fails"""
        
        messagebox.showinfo("Cookies Setup Guide", help_text)
    
    def load_cookies_file(self):
        """Load a cookies file"""
        file_path = filedialog.askopenfilename(
            title="Select cookies file",
            filetypes=[('Text files', '*.txt'), ('All files', '*.*')]
        )
        
        if file_path:
            try:
                # Detect platform from filename
                filename = os.path.basename(file_path).lower()
                platform = "unknown"
                
                if 'instagram' in filename:
                    platform = "Instagram"
                elif 'facebook' in filename or 'fb' in filename:
                    platform = "Facebook"
                elif 'tiktok' in filename:
                    platform = "TikTok"
                elif 'douyin' in filename:
                    platform = "Douyin"
                elif 'rednote' in filename or 'xiaohongshu' in filename or 'xhs' in filename:
                    platform = "RedNote/Xiaohongshu"
                elif 'youtube' in filename or 'yt' in filename:
                    platform = "YouTube"
                
                # Copy cookies file to application directory
                app_dir = os.path.dirname(os.path.abspath(__file__))
                dest_path = os.path.join(app_dir, os.path.basename(file_path))
                shutil.copy2(file_path, dest_path)
                
                self.cookies_status_var.set(f"✅ {platform} cookies loaded")
                self.log_download(f"Cookies loaded: {os.path.basename(file_path)}")
                
                # Store cookies path for enhanced downloader
                self.loaded_cookies_path = dest_path
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to load cookies:\n{str(e)}")
                self.cookies_status_var.set("Failed to load cookies")
    
    def fetch_download_formats(self):
        url = self.video_url.get().strip()
        if not url:
            messagebox.showerror("Error", "Please enter a video URL first.")
            return
            
        try:
            from enhanced_downloader import EnhancedVideoDownloader
            import yt_dlp
        except ImportError:
            self.log_download("Error: yt-dlp library not found. Please install it using 'pip install yt-dlp'")
            messagebox.showerror("Error", "yt-dlp not installed. Install with: pip install yt-dlp")
            return

        try:
            self.download_status_var.set("Analyzing URL...")
            self.log_download("="*50)
            self.log_download(f"Fetching info for: {url}")
            
            # Use enhanced downloader to fetch formats
            downloader = EnhancedVideoDownloader(self)
            formats_list, platform = downloader.fetch_formats(url)
            
            # Update resolution combo box
            if formats_list:
                values = [f"{h}p" for h in formats_list]
                values.insert(0, "best")  # Add 'best' option at the beginning
            else:
                values = ["best"]
            
            self.download_resolution_combo['values'] = values
            self.download_resolution_var.set(values[0])
            
            # Update status with platform info
            platform_emoji = {
                'youtube': '📺',
                'tiktok': '🎵',
                'douyin': '🇨🇳',
                'rednote': '🔴',
                'instagram': '📷',
                'facebook': '📘',
                'twitter': '🐦',
            }
            
            emoji = platform_emoji.get(platform, '🎬')
            self.download_status_var.set(f"{emoji} {platform.upper()} - Formats ready")
            self.log_download(f"Available resolutions: {', '.join(values)}")
            self.log_download("="*50)
            
        except Exception as e:
            self.download_status_var.set("Failed to fetch formats")
            self.log_download(f"Error: {e}")
            messagebox.showerror("Error", f"Failed to fetch formats:\n{e}")

    def browse_download_output_folder(self):
        folder = filedialog.askdirectory(title="Select download output folder")
        if folder:
            self.download_output_folder.set(folder)
            # persist in config
            self.config['download_output_folder'] = folder
            self.save_config()

    def log_download(self, message):
        if hasattr(self, 'download_log_text') and self.download_log_text.winfo_exists():
            self.download_log_text.insert(tk.END, f"{message}\n")
            self.download_log_text.see(tk.END)
            self.root.update_idletasks()

    def start_video_download(self):
        if self.downloading:
            messagebox.showinfo("Info", "A download is already in progress.")
            return

        url = self.video_url.get()
        if not url:
            messagebox.showerror("Error", "Please enter a video URL.")
            return

        self.downloading = True
        self.download_btn.config(state='disabled')
        self.download_progress['value'] = 0
        self.download_status_var.set("Starting download...")
        self.clear_download_log()

        threading.Thread(target=self.video_download_worker, args=(url,), daemon=True).start()

    def get_download_folder_path(self):
        today_str = datetime.now().strftime("%Y-%m-%d")

        # Lock to ensure thread-safe access to config
        with threading.Lock():
            sequence_info = self.config.get('download_sequence', {"date": "", "number": 0})

            if sequence_info.get('date') == today_str:
                sequence_info['number'] += 1
            else:
                sequence_info['date'] = today_str
                sequence_info['number'] = 1

            self.config['download_sequence'] = sequence_info
            self.save_config()

            folder_name = f"{today_str}-{sequence_info['number']}"

            # Get base output folder: prefer downloader setting, fallback to main output, else default
            base_output_folder = (
                (self.download_output_folder.get() if hasattr(self, 'download_output_folder') and self.download_output_folder.get() else self.output_folder.get())
                or os.path.join(os.getcwd(), 'VideoDownloads')
            )

            final_path = os.path.join(base_output_folder, folder_name)
            os.makedirs(final_path, exist_ok=True)

            return final_path

    def video_download_worker(self, url):
        try:
            # Import enhanced downloader
            try:
                from enhanced_downloader import EnhancedVideoDownloader
                import yt_dlp
            except ImportError as e:
                self.log_download(f"Error: Missing module - {str(e)}")
                self.log_download("Please install: pip install yt-dlp")
                raise

            output_path = self.get_download_folder_path()
            self.log_download(f"Output folder: {output_path}")
            self.log_download("="*50)

            # Initialize enhanced downloader
            downloader = EnhancedVideoDownloader(self)
            
            def progress_hook(d):
                try:
                    if d['status'] == 'downloading':
                        total_bytes = d.get('total_bytes') or d.get('total_bytes_estimate')
                        if total_bytes:
                            percentage = (d['downloaded_bytes'] / total_bytes) * 100
                            self.download_progress['value'] = percentage
                            
                            # Format download speed and ETA with proper type handling
                            status_msg = f"Downloading... {percentage:.1f}%"
                            
                            speed = d.get('speed')
                            if speed and speed > 0:
                                try:
                                    speed_mb = float(speed) / (1024 * 1024)
                                    status_msg += f" | Speed: {speed_mb:.1f} MB/s"
                                except (TypeError, ValueError):
                                    pass
                            
                            eta = d.get('eta')
                            if eta is not None:
                                try:
                                    # Handle both int and float ETA values
                                    eta_val = int(eta) if isinstance(eta, (int, float)) else eta
                                    status_msg += f" | ETA: {eta_val}s"
                                except (TypeError, ValueError):
                                    pass
                            
                            self.download_status_var.set(status_msg)
                        else:
                            # No total bytes info, show indeterminate progress
                            self.download_status_var.set("Downloading...")
                            
                    elif d['status'] == 'finished':
                        self.download_progress['value'] = 100
                        self.download_status_var.set("Processing video...")
                        
                    self.root.update_idletasks()
                except Exception as e:
                    self.log_download(f"Progress update error: {str(e)}")
                    # Continue without updating progress

            # Get chosen resolution
            resolution = (self.download_resolution_var.get() if hasattr(self, 'download_resolution_var') else 'best').strip()
            
            # Download using enhanced downloader
            success = downloader.download_video(url, output_path, resolution, progress_hook)
            
            if success:
                self.log_download("="*50)
                self.log_download("✅ DOWNLOAD COMPLETED SUCCESSFULLY!")
                self.log_download("="*50)
                self.download_status_var.set("Download complete!")
                messagebox.showinfo("Success", f"Video downloaded successfully!\n\nLocation:\n{output_path}")
            else:
                raise Exception("Download failed")

        except Exception as e:
            error_msg = f"Download failed: {str(e)}"
            self.log_download(f"❌ ERROR: {error_msg}")
            self.download_status_var.set("Download failed!")
            messagebox.showerror("Error", error_msg)
        finally:
            self.downloading = False
            self.download_btn.config(state='normal')
            self.download_progress['value'] = 0

    class YtDlpLogger:
        def __init__(self, gui):
            self.gui = gui

        def debug(self, msg):
            # For compatibility, yt-dlp expects these methods.
            # We can choose to log them or ignore them.
            if "youtube" in msg.lower() or "download" in msg.lower():
                 self.gui.log_download(f"[yt-dlp-debug] {msg}")
            pass

        def warning(self, msg):
            self.gui.log_download(f"[yt-dlp-warning] {msg}")

        def error(self, msg):
            self.gui.log_download(f"[yt-dlp-error] {msg}")

    def setup_main_controls(self, parent):
        """Setup main controls dengan spacing yang konsisten"""
        CARD_PADDING = 12
        SECTION_SPACING = 10
        BUTTON_WIDTH = 80

        header_frame = ttk.Frame(parent)
        header_frame.pack(fill='x', pady=(5, SECTION_SPACING), padx=12)

        title_label = ttk.Label(header_frame, text="Audio Processing Pipeline", style="Title.TLabel")
        title_label.pack(anchor='w')

        subtitle_label = ttk.Label(header_frame, text="Convert speech → AI rephrase → new speech", style="Info.TLabel")
        subtitle_label.pack(anchor='w', pady=(2, 0))

        # Tutorial Section for Audio Pipeline
        tutorial_card = ttk.LabelFrame(parent, text="📖 How to Use Audio Pipeline / Cara Penggunaan Audio Pipeline", padding=CARD_PADDING)
        tutorial_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)
        
        # Create expandable tutorial with language toggle
        self.pipeline_tutorial_expanded = tk.BooleanVar(value=False)
        self.pipeline_tutorial_language = tk.StringVar(value="en")
        
        # Header with toggle and language selection
        pipeline_header = ttk.Frame(tutorial_card)
        pipeline_header.pack(fill='x')
        
        self.pipeline_tutorial_btn = ttk.Button(pipeline_header, text="▶ Show Tutorial / Tampilkan Panduan", 
                                               command=self.toggle_pipeline_tutorial, style="Small.TButton")
        self.pipeline_tutorial_btn.pack(side='left')
        
        # Language selection for pipeline tutorial
        pipeline_lang_frame = ttk.Frame(pipeline_header)
        pipeline_lang_frame.pack(side='right')
        ttk.Label(pipeline_lang_frame, text="Language/Bahasa:").pack(side='left', padx=(10, 5))
        ttk.Radiobutton(pipeline_lang_frame, text="English", variable=self.pipeline_tutorial_language, value="en",
                       command=self.update_pipeline_tutorial_language).pack(side='left')
        ttk.Radiobutton(pipeline_lang_frame, text="Indonesia", variable=self.pipeline_tutorial_language, value="id",
                       command=self.update_pipeline_tutorial_language).pack(side='left', padx=(5, 0))
        
        # Tutorial content frame (initially hidden)
        self.pipeline_tutorial_content = ttk.Frame(tutorial_card)
        
        # Create frame for text and scrollbar
        text_frame = ttk.Frame(self.pipeline_tutorial_content)
        text_frame.pack(fill='both', expand=True, pady=(5, 0))
        
        # Tutorial text widget
        self.pipeline_tutorial_text = tk.Text(text_frame, wrap=tk.WORD, height=15,
                              font=('Segoe UI', 9), relief='flat',
                              bg='#2b2b2b', fg='#ffffff',
                              padx=10, pady=10)
        self.pipeline_tutorial_text.pack(side='left', fill='both', expand=True)
        
        # Add scrollbar
        tutorial_scrollbar = ttk.Scrollbar(text_frame, orient='vertical', command=self.pipeline_tutorial_text.yview)
        tutorial_scrollbar.pack(side='right', fill='y')
        self.pipeline_tutorial_text.config(yscrollcommand=tutorial_scrollbar.set)
        
        # Configure text tags
        self.pipeline_tutorial_text.tag_config("heading", font=('Segoe UI', 10, 'bold'), foreground='#00d4ff')
        self.pipeline_tutorial_text.tag_config("subheading", font=('Segoe UI', 9, 'bold'), foreground='#90ee90')
        self.pipeline_tutorial_text.tag_config("normal", font=('Segoe UI', 9), foreground='#ffffff')
        self.pipeline_tutorial_text.tag_config("step", font=('Segoe UI', 9), foreground='#ffffff')
        self.pipeline_tutorial_text.tag_config("tip", font=('Segoe UI', 9), foreground='#ffeb3b')
        self.pipeline_tutorial_text.tag_config("warning", font=('Segoe UI', 9), foreground='#ff9800')
        
        # Load initial language content
        self.update_pipeline_tutorial_language()
        
        # Bind mouse wheel scrolling
        def _on_pipeline_mousewheel(event):
            self.pipeline_tutorial_text.yview_scroll(int(-1*(event.delta/120)*3), "units")
            return "break"
        
        self.pipeline_tutorial_text.bind("<MouseWheel>", _on_pipeline_mousewheel)
        text_frame.bind("<MouseWheel>", _on_pipeline_mousewheel)
        
        # Quick action buttons and scroll navigation
        tutorial_nav = ttk.Frame(tutorial_card)
        tutorial_nav.pack(fill='x', pady=(5, 0))
        
        # Scroll navigation buttons
        ttk.Button(tutorial_nav, text="⬆ Top", 
                  command=lambda: self.pipeline_tutorial_text.see('1.0'),
                  width=8, style="Small.TButton").pack(side='left', padx=(0, 5))
        ttk.Button(tutorial_nav, text="⬇ Bottom", 
                  command=lambda: self.pipeline_tutorial_text.see('end'),
                  width=8, style="Small.TButton").pack(side='left', padx=(0, 10))
        
        # Separator
        ttk.Separator(tutorial_nav, orient='vertical').pack(side='left', fill='y', padx=(0, 10))
        
        # Action buttons
        ttk.Button(tutorial_nav, text="🔑 Setup API Keys", 
                  command=lambda: self.notebook.select(self.notebook.index("end")-1),
                  style="Small.TButton").pack(side='left', padx=(0, 5))
        ttk.Button(tutorial_nav, text="📺 Example Workflow", 
                  command=self.show_pipeline_example,
                  style="Small.TButton").pack(side='left')

        input_card = ttk.LabelFrame(parent, text="🎵 Input Audio File", padding=CARD_PADDING)
        input_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        file_container = ttk.Frame(input_card)
        file_container.pack(fill='x')
        file_container.columnconfigure(0, weight=1)
        file_container.columnconfigure(1, weight=0, minsize=BUTTON_WIDTH)

        self.file_path = tk.StringVar()
        file_entry = ttk.Entry(file_container, textvariable=self.file_path, font=('Segoe UI', 9))
        file_entry.grid(row=0, column=0, sticky='ew', padx=(0, 8))

        browse_btn = ttk.Button(file_container, text="Browse", command=self.browse_file,
                               width=10, style="Small.TButton")
        browse_btn.grid(row=0, column=1, sticky='ew')

        self.file_info_var = tk.StringVar(value="No file selected")
        self.file_info_label = ttk.Label(input_card, textvariable=self.file_info_var, style="Info.TLabel")
        self.file_info_label.pack(anchor='w', pady=(6, 0))

        output_card = ttk.LabelFrame(parent, text="📂 Output Settings", padding=CARD_PADDING)
        output_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        output_container = ttk.Frame(output_card)
        output_container.pack(fill='x')
        output_container.columnconfigure(0, weight=1)
        output_container.columnconfigure(1, weight=0, minsize=BUTTON_WIDTH)

        self.output_folder = tk.StringVar(value=self.config.get('output_folder', ''))
        output_entry = ttk.Entry(output_container, textvariable=self.output_folder, font=('Segoe UI', 9))
        output_entry.grid(row=0, column=0, sticky='ew', padx=(0, 8))

        output_browse_btn = ttk.Button(output_container, text="Select", command=self.browse_output_folder,
                                      width=10, style="Small.TButton")
        output_browse_btn.grid(row=0, column=1, sticky='ew')

        options_card = ttk.LabelFrame(parent, text="⚙️ Processing Options", padding=CARD_PADDING)
        options_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        # Tambahkan Language Selection di bagian atas options_card
        lang_frame = ttk.Frame(options_card)
        lang_frame.pack(fill='x', pady=(0, 12))
        lang_frame.columnconfigure(1, weight=1)

        ttk.Label(lang_frame, text="Language:", style="Heading.TLabel").grid(row=0, column=0, sticky='w', padx=(0, 5))

        self.language_preference = tk.StringVar(value=self.config.get('language_preference', 'auto'))
        language_combo = ttk.Combobox(lang_frame, textvariable=self.language_preference,
                                      values=['auto', 'id', 'en', 'es', 'pt', 'ch'], state='readonly', width=12)
        language_combo.grid(row=0, column=1, sticky='w')
        language_combo.bind('<<ComboboxSelected>>', self.save_language_preference)

        # Tooltip untuk menjelaskan pilihan bahasa
        self.create_language_tooltip(language_combo)

        # Separator
        lang_separator = ttk.Separator(options_card, orient='horizontal')
        lang_separator.pack(fill='x', pady=(0, 8))

        # Dalam setup_main_controls, tambahkan pilihan TTS provider
        tts_provider_frame = ttk.Frame(options_card)
        tts_provider_frame.pack(fill='x', pady=(8, 0))

        ttk.Label(tts_provider_frame, text="TTS Provider:", style="Heading.TLabel").pack(side='left')
        self.tts_provider = tk.StringVar(value="elevenlabs")
        tts_combo = ttk.Combobox(tts_provider_frame, textvariable=self.tts_provider,
                                values=['elevenlabs', 'gemini'], state='readonly', width=12)
        tts_combo.pack(side='left', padx=(8, 0))
        tts_combo.bind('<<ComboboxSelected>>', self._on_tts_provider_change)

        # --- Frame untuk pengaturan provider-spesifik ---
        self.provider_settings_frame = ttk.Frame(options_card)
        self.provider_settings_frame.pack(fill='x', pady=(8, 0))

        # --- Pengaturan ElevenLabs ---
        self.elevenlabs_settings_frame = ttk.Frame(self.provider_settings_frame)

        elevenlabs_grid = ttk.Frame(self.elevenlabs_settings_frame)
        elevenlabs_grid.pack(fill='x')
        elevenlabs_grid.columnconfigure(1, weight=1)

        # Row 0: Last Used Voices
        ttk.Label(elevenlabs_grid, text="Last Used:", style="Heading.TLabel").grid(row=0, column=0, sticky='w', padx=(0, 5))
        self.voice_history_var = tk.StringVar()
        self.voice_history_combo = ttk.Combobox(elevenlabs_grid, textvariable=self.voice_history_var, state='readonly', font=('Segoe UI', 9))
        self.voice_history_combo.grid(row=0, column=1, sticky='ew')
        self.voice_history_combo.bind('<<ComboboxSelected>>', self.on_voice_history_selected)

        # Row 1: Voice ID Entry
        ttk.Label(elevenlabs_grid, text="Voice ID:", style="Heading.TLabel").grid(row=1, column=0, sticky='w', padx=(0, 5), pady=(4, 0))
        self.voice_id = tk.StringVar(value=self.config.get('voice_id', "HuK8QKF35exsCh2e7fLT"))
        voice_entry = ttk.Entry(elevenlabs_grid, textvariable=self.voice_id, font=('Segoe UI', 9))
        voice_entry.grid(row=1, column=1, sticky='ew', pady=(4, 0))
        voice_entry.bind('<FocusOut>', self.save_voice_id)
        voice_entry.bind('<Return>', self.save_voice_id)

        # Row 2: Model ID
        ttk.Label(elevenlabs_grid, text="Model:", style="Heading.TLabel").grid(row=2, column=0, sticky='w', padx=(0, 5), pady=(4,0))
        self.model_id = tk.StringVar(value="eleven_multilingual_v2")
        model_entry = ttk.Entry(elevenlabs_grid, textvariable=self.model_id, font=('Segoe UI', 9))
        model_entry.grid(row=2, column=1, sticky='ew', pady=(4,0))


        # --- Pengaturan Gemini ---
        self.gemini_settings_frame = ttk.Frame(self.provider_settings_frame)

        gemini_grid = ttk.Frame(self.gemini_settings_frame)
        gemini_grid.pack(fill='x')
        gemini_grid.columnconfigure(1, weight=1)

        # Row 0: Last Used Gemini Voices
        ttk.Label(gemini_grid, text="Last Used:", style="Heading.TLabel").grid(row=0, column=0, sticky='w', padx=(0, 5))
        self.gemini_voice_history_var = tk.StringVar()
        self.gemini_voice_history_combo = ttk.Combobox(gemini_grid, textvariable=self.gemini_voice_history_var, state='readonly', font=('Segoe UI', 9))
        self.gemini_voice_history_combo.grid(row=0, column=1, sticky='ew')
        self.gemini_voice_history_combo.bind('<<ComboboxSelected>>', self.on_gemini_voice_history_selected)

        # Row 1: Gemini Voice Name
        ttk.Label(gemini_grid, text="Voice Name:", style="Heading.TLabel").grid(row=1, column=0, sticky='w', padx=(0, 5), pady=(4, 0))
        self.gemini_voice_name = tk.StringVar(value=self.config.get('gemini_voice_name', "Kore"))
        gemini_voice_entry = ttk.Entry(gemini_grid, textvariable=self.gemini_voice_name, font=('Segoe UI', 9))
        gemini_voice_entry.grid(row=1, column=1, sticky='ew', pady=(4, 0))
        gemini_voice_entry.bind('<FocusOut>', self.save_gemini_voice_name)
        gemini_voice_entry.bind('<Return>', self.save_gemini_voice_name)

        # Initial UI state
        self._on_tts_provider_change()

        tempo_separator = ttk.Separator(options_card, orient='horizontal')
        tempo_separator.pack(fill='x', pady=(8, 8))

        tempo_label = ttk.Label(options_card, text="Advanced Tempo Matching", style="Heading.TLabel")
        tempo_label.pack(anchor='w', pady=(0, 6))

        self.enable_silence_removal = tk.BooleanVar(value=True)
        silence_check = ttk.Checkbutton(options_card, text="Remove silence for tempo matching",
                                          variable=self.enable_silence_removal)
        silence_check.pack(anchor='w', pady=(0, 6))

        threshold_frame = ttk.Frame(options_card)
        threshold_frame.pack(fill='x')

        ttk.Label(threshold_frame, text="Silence threshold (dB):", style="Heading.TLabel").pack(side='left')
        self.silence_threshold = tk.StringVar(value="-40")
        threshold_entry = ttk.Entry(threshold_frame, textvariable=self.silence_threshold, width=8, font=('Segoe UI', 9))
        threshold_entry.pack(side='left', padx=(8, 0))

        # Auto-Caption integration (Post-VO): generate ASS from final VO
        self.generate_ass_from_final_vo = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_card,
                        text="Generate ASS auto-caption from final VO (scribe_v1 word-level)",
                        variable=self.generate_ass_from_final_vo).pack(anchor='w', pady=(8, 0))

        control_card = ttk.LabelFrame(parent, text="🎯 Actions", padding=CARD_PADDING)
        control_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        button_frame = ttk.Frame(control_card)
        button_frame.pack(fill='x')
        button_frame.columnconfigure(0, weight=1)
        button_frame.columnconfigure(1, weight=1)

        self.process_btn = ttk.Button(button_frame, text="▶️ Start Processing",
                                     command=self.start_processing, style="Accent.TButton")
        self.process_btn.grid(row=0, column=0, sticky='ew', padx=(0, 4))

        self.stop_btn = ttk.Button(button_frame, text="⏹️ Stop",
                                  command=self.stop_processing, state='disabled')
        self.stop_btn.grid(row=0, column=1, sticky='ew', padx=(4, 0))

        progress_frame = ttk.Frame(control_card)
        progress_frame.pack(fill='x', pady=(10, 0))

        self.progress = ttk.Progressbar(progress_frame, mode='indeterminate')
        self.progress.pack(fill='x', pady=(0, 6))

        self.status_var = tk.StringVar(value="Ready - Select an audio file to begin processing")
        status_label = ttk.Label(progress_frame, textvariable=self.status_var, style="Info.TLabel")
        status_label.pack(anchor='w')

        log_card = ttk.LabelFrame(parent, text="📋 Processing Log", padding=CARD_PADDING)
        log_card.pack(fill='both', expand=True, pady=(0, 5), padx=12)

        self.log_text = scrolledtext.ScrolledText(
            log_card, wrap=tk.WORD, height=6, font=('Consolas', 8),
            # Colors will be handled by ttkbootstrap theme
        )
        self.log_text.pack(fill='both', expand=True, pady=(0, 8))

        clear_log_btn = ttk.Button(log_card, text="Clear Log", command=self.clear_log, style="Small.TButton")
        clear_log_btn.pack(side='left')

    def setup_extractor_controls(self, parent):
        """Setup extractor dengan layout yang konsisten dan sederhana"""
        CARD_PADDING = 12
        SECTION_SPACING = 10
        BUTTON_WIDTH = 80

        header_frame = ttk.Frame(parent)
        header_frame.pack(fill='x', pady=(5, SECTION_SPACING), padx=12)

        title_label = ttk.Label(header_frame, text="Video to Audio Extractor", style="Title.TLabel")
        title_label.pack(anchor='w')

        subtitle_label = ttk.Label(header_frame, text="Extract high-quality audio from video files", style="Info.TLabel")
        subtitle_label.pack(anchor='w', pady=(2, 0))

        input_card = ttk.LabelFrame(parent, text="📹 Video Input", padding=CARD_PADDING)
        input_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        video_container = ttk.Frame(input_card)
        video_container.pack(fill='x')
        video_container.columnconfigure(0, weight=1)
        video_container.columnconfigure(1, weight=0, minsize=BUTTON_WIDTH)

        self.video_path = tk.StringVar()
        video_entry = ttk.Entry(video_container, textvariable=self.video_path, font=('Segoe UI', 9))
        video_entry.grid(row=0, column=0, sticky='ew', padx=(0, 8))

        video_browse_btn = ttk.Button(video_container, text="Browse", command=self.browse_video_file,
                                     width=10, style="Small.TButton")
        video_browse_btn.grid(row=0, column=1, sticky='ew')

        output_card = ttk.LabelFrame(parent, text="💾 Output Settings", padding=CARD_PADDING)
        output_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        ttk.Label(output_card, text="Output file:", style="Heading.TLabel").pack(anchor='w', pady=(0, 4))

        output_path_container = ttk.Frame(output_card)
        output_path_container.pack(fill='x', pady=(0, 8))
        output_path_container.columnconfigure(0, weight=1)
        output_path_container.columnconfigure(1, weight=0, minsize=BUTTON_WIDTH)

        self.extract_output_path = tk.StringVar()
        extract_entry = ttk.Entry(output_path_container, textvariable=self.extract_output_path, font=('Segoe UI', 9))
        extract_entry.grid(row=0, column=0, sticky='ew', padx=(0, 8))

        extract_browse_btn = ttk.Button(output_path_container, text="Save As", command=self.browse_extract_output,
                                       width=10, style="Small.TButton")
        extract_browse_btn.grid(row=0, column=1, sticky='ew')

        self.audio_format = tk.StringVar(value="mp3")
        self.bitrate = tk.StringVar(value="320k")
        self.sample_rate = tk.StringVar(value="44100")
        self.volume = tk.DoubleVar(value=1.0)

        control_card = ttk.LabelFrame(parent, text="🎬 Actions", padding=CARD_PADDING)
        control_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        button_container = ttk.Frame(control_card)
        button_container.pack(fill='x')
        button_container.columnconfigure(0, weight=1)
        button_container.columnconfigure(1, weight=0, minsize=90)

        self.extract_btn = ttk.Button(button_container, text="🎵 Extract Audio",
                                    command=self.start_audio_extraction, style="Accent.TButton")
        self.extract_btn.grid(row=0, column=0, sticky='ew', padx=(0, 8))

        self.extract_stop_btn = ttk.Button(button_container, text="⏹️ Stop",
                                         command=self.stop_audio_extraction, state='disabled')
        self.extract_stop_btn.grid(row=0, column=1, sticky='ew')

        progress_section = ttk.Frame(control_card)
        progress_section.pack(fill='x', pady=(10, 0))

        self.extract_progress = ttk.Progressbar(progress_section, mode='determinate')
        self.extract_progress.pack(fill='x', pady=(0, 6))

        self.extract_status_var = tk.StringVar(value="Ready to extract audio from video file")
        extract_status_label = ttk.Label(progress_section, textvariable=self.extract_status_var, style="Info.TLabel")
        extract_status_label.pack(anchor='w')

        log_card = ttk.LabelFrame(parent, text="📋 Extraction Log", padding=CARD_PADDING)
        log_card.pack(fill='both', expand=True, pady=(0, 5), padx=12)

        self.extract_log_text = scrolledtext.ScrolledText(
            log_card, wrap=tk.WORD, height=6, font=('Consolas', 8),
            # Colors will be handled by ttkbootstrap theme
        )
        self.extract_log_text.pack(fill='both', expand=True, pady=(0, 8))

        clear_extract_log_btn = ttk.Button(log_card, text="Clear Log", command=self.clear_extract_log, style="Small.TButton")
        clear_extract_log_btn.pack(side='left')

    def setup_api_controls(self, parent):
        """Setup API management dengan layout konsisten"""
        CARD_PADDING = 12
        SECTION_SPACING = 10

        header_frame = ttk.Frame(parent)
        header_frame.pack(fill='x', pady=(5, SECTION_SPACING), padx=12)

        title_label = ttk.Label(header_frame, text="API Key Management", style="Title.TLabel")
        title_label.pack(anchor='w')

        subtitle_label = ttk.Label(header_frame, text="Manage your AI service API keys securely", style="Info.TLabel")
        subtitle_label.pack(anchor='w', pady=(2, 0))

        # Comprehensive API Tutorial Section
        tutorial_card = ttk.LabelFrame(parent, text="📖 Complete API Setup Guide / Panduan Lengkap API", padding=CARD_PADDING)
        tutorial_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)
        
        # Create expandable tutorial with language selection
        self.api_tutorial_expanded = tk.BooleanVar(value=False)
        self.api_tutorial_language = tk.StringVar(value="en")
        
        # Header with toggle and language selection
        api_tutorial_header = ttk.Frame(tutorial_card)
        api_tutorial_header.pack(fill='x')
        
        self.api_tutorial_btn = ttk.Button(api_tutorial_header, text="▶ Show Complete Guide / Tampilkan Panduan", 
                                          command=self.toggle_api_tutorial, style="Small.TButton")
        self.api_tutorial_btn.pack(side='left')
        
        # Language selection for API tutorial
        api_lang_frame = ttk.Frame(api_tutorial_header)
        api_lang_frame.pack(side='right')
        ttk.Label(api_lang_frame, text="Language/Bahasa:").pack(side='left', padx=(10, 5))
        ttk.Radiobutton(api_lang_frame, text="English", variable=self.api_tutorial_language, value="en",
                       command=self.update_api_tutorial_language).pack(side='left')
        ttk.Radiobutton(api_lang_frame, text="Indonesia", variable=self.api_tutorial_language, value="id",
                       command=self.update_api_tutorial_language).pack(side='left', padx=(5, 0))
        
        # Tutorial content frame (initially hidden)
        self.api_tutorial_content = ttk.Frame(tutorial_card)
        
        # Create frame for text and scrollbar
        api_text_frame = ttk.Frame(self.api_tutorial_content)
        api_text_frame.pack(fill='both', expand=True, pady=(5, 0))
        
        # Create scrolled text for tutorial
        self.api_tutorial_text = tk.Text(api_text_frame, wrap=tk.WORD, height=20,
                              font=('Segoe UI', 9), relief='flat',
                              bg='#2b2b2b', fg='#ffffff',
                              padx=10, pady=10)
        self.api_tutorial_text.pack(side='left', fill='both', expand=True)
        
        # Add scrollbar
        tutorial_scrollbar = ttk.Scrollbar(api_text_frame, orient='vertical', command=self.api_tutorial_text.yview)
        tutorial_scrollbar.pack(side='right', fill='y')
        self.api_tutorial_text.config(yscrollcommand=tutorial_scrollbar.set)
        
        # Configure text tags
        self.api_tutorial_text.tag_config("heading", font=('Segoe UI', 10, 'bold'), foreground='#00d4ff')
        self.api_tutorial_text.tag_config("subheading", font=('Segoe UI', 9, 'bold'), foreground='#90ee90')
        self.api_tutorial_text.tag_config("normal", font=('Segoe UI', 9), foreground='#ffffff')
        self.api_tutorial_text.tag_config("step", font=('Segoe UI', 9), foreground='#ffffff')
        self.api_tutorial_text.tag_config("tip", font=('Segoe UI', 9), foreground='#ffeb3b')
        self.api_tutorial_text.tag_config("warning", font=('Segoe UI', 9), foreground='#ff9800')
        
        # Load initial content
        self.update_api_tutorial_language()
        
        # Bind mouse wheel scrolling
        def _on_api_mousewheel(event):
            self.api_tutorial_text.yview_scroll(int(-1*(event.delta/120)*3), "units")
            return "break"
        
        self.api_tutorial_text.bind("<MouseWheel>", _on_api_mousewheel)
        api_text_frame.bind("<MouseWheel>", _on_api_mousewheel)
        
        # Quick action buttons and navigation
        api_nav = ttk.Frame(tutorial_card)
        api_nav.pack(fill='x', pady=(5, 0))
        
        # Scroll navigation
        ttk.Button(api_nav, text="⬆ Top", 
                  command=lambda: self.api_tutorial_text.see('1.0'),
                  width=8, style="Small.TButton").pack(side='left', padx=(0, 5))
        ttk.Button(api_nav, text="⬇ Bottom", 
                  command=lambda: self.api_tutorial_text.see('end'),
                  width=8, style="Small.TButton").pack(side='left', padx=(0, 10))
        
        # Separator
        ttk.Separator(api_nav, orient='vertical').pack(side='left', fill='y', padx=(0, 10))
        
        # Action buttons
        ttk.Button(api_nav, text="🌐 Get Gemini Key", 
                  command=lambda: self._open_url("https://aistudio.google.com/"),
                  style="Small.TButton").pack(side='left', padx=(0, 5))
        ttk.Button(api_nav, text="🎤 Get ElevenLabs Key", 
                  command=lambda: self._open_url("https://elevenlabs.io/"),
                  style="Small.TButton").pack(side='left', padx=(0, 5))
        ttk.Button(api_nav, text="🔄 Check Key Status", 
                  command=self.check_all_keys_status,
                  style="Small.TButton").pack(side='left')

        # API service definitions
        apis = [
            ("🤖 Gemini AI", "gemini", "Speech recognition and text rephrasing"),
            ("🎙️ ElevenLabs", "elevenlabs", "Text-to-speech conversion")
        ]

        for api_name, api_type, description in apis:
            api_card = ttk.LabelFrame(parent, text=api_name, padding=CARD_PADDING)
            api_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

            desc_label = ttk.Label(api_card, text=description, style="Info.TLabel")
            desc_label.pack(anchor='w', pady=(0, 10))

            ttk.Label(api_card, text="Add new API key:", style="Heading.TLabel").pack(anchor='w', pady=(0, 4))

            input_frame = ttk.Frame(api_card)
            input_frame.pack(fill='x', pady=(0, 10))
            input_frame.columnconfigure(0, weight=1)
            input_frame.columnconfigure(1, weight=0, minsize=80)

            entry = ttk.Entry(input_frame, show="*", font=('Consolas', 8))
            entry.grid(row=0, column=0, sticky='ew', padx=(0, 8))
            setattr(self, f"{api_type}_key_entry", entry)

            add_btn = ttk.Button(input_frame, text="Add Key", command=lambda t=api_type: self.add_api_key(t),
                               style="Small.TButton")
            add_btn.grid(row=0, column=1, sticky='ew')

            ttk.Label(api_card, text="Stored keys:", style="Heading.TLabel").pack(anchor='w', pady=(0, 6))

            list_container = ttk.Frame(api_card)
            list_container.pack(fill='x')
            list_container.columnconfigure(0, weight=1)
            list_container.columnconfigure(1, weight=0, minsize=70)

            listbox = tk.Listbox(list_container, height=4, font=('Consolas', 8),
                               borderwidth=0, highlightthickness=0)
            listbox.grid(row=0, column=0, sticky='ew', padx=(0, 8))
            setattr(self, f"{api_type}_listbox", listbox)

            btn_container = ttk.Frame(list_container)
            btn_container.grid(row=0, column=1, sticky='ns')

            delete_btn = ttk.Button(btn_container, text="Delete", command=lambda t=api_type: self.delete_api_key(t),
                                   style="Small.TButton")
            delete_btn.pack(fill='x', pady=(0, 4))

            clear_btn = ttk.Button(btn_container, text="Clear All", command=lambda t=api_type: self.clear_all_keys(t),
                                  style="Small.TButton")
            clear_btn.pack(fill='x')

    # ===================================================================
    # START: METHODS FROM 'update smart title tab.txt'
    # ===================================================================

    def setup_title_controls_enhanced(self, parent):
        """Enhanced title generator controls with all optimizations"""
        CARD_PADDING = 12
        SECTION_SPACING = 10

        # Header
        header_frame = ttk.Frame(parent)
        header_frame.pack(fill='x', pady=(5, SECTION_SPACING), padx=12)

        title_label = ttk.Label(header_frame, text="AI Title & Subtitle Generator", style="Title.TLabel")
        title_label.pack(anchor='w')

        subtitle_label = ttk.Label(header_frame, text="Generate attention-grabbing titles based on your text content", style="Info.TLabel")
        subtitle_label.pack(anchor='w', pady=(2, 0))

        # Input Section
        input_card = ttk.LabelFrame(parent, text="📄 Content Input", padding=CARD_PADDING)
        input_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        # File input
        ttk.Label(input_card, text="Import from file (SRT/TXT):", style="Heading.TLabel").pack(anchor='w', pady=(0, 4))

        file_container = ttk.Frame(input_card)
        file_container.pack(fill='x', pady=(0, 8))
        file_container.columnconfigure(0, weight=1)
        file_container.columnconfigure(1, weight=0, minsize=80)
        file_container.columnconfigure(2, weight=0, minsize=80)

        self.title_input_path = tk.StringVar()
        file_entry = ttk.Entry(file_container, textvariable=self.title_input_path, font=('Segoe UI', 9))
        file_entry.grid(row=0, column=0, sticky='ew', padx=(0, 8))

        browse_title_btn = ttk.Button(file_container, text="Browse", command=self.browse_title_input,
                                     width=10, style="Small.TButton")
        browse_title_btn.grid(row=0, column=1, sticky='ew', padx=(0, 4))

        load_file_btn = ttk.Button(file_container, text="Load", command=self.load_title_file,
                                  width=10, style="Small.TButton")
        load_file_btn.grid(row=0, column=2, sticky='ew')

        # Text input
        ttk.Label(input_card, text="Or paste text directly:", style="Heading.TLabel").pack(anchor='w', pady=(8, 4))

        self.title_text_input = scrolledtext.ScrolledText(
            input_card, wrap=tk.WORD, height=6, font=('Segoe UI', 9)
        )
        self.title_text_input.pack(fill='x', expand=True, pady=(0, 8))

        # Generation options
        options_card = ttk.LabelFrame(parent, text="⚙️ Generation Options", padding=CARD_PADDING)
        options_card.pack(fill='x', pady=(0, SECTION_SPACING), padx=12)

        # Auto-export option
        self.auto_export = tk.BooleanVar(value=False)
        export_check = ttk.Checkbutton(options_card, text="Auto-export results to file",
                                      variable=self.auto_export)
        export_check.pack(anchor='w')

        # Action buttons
        action_frame = ttk.Frame(options_card)
        action_frame.pack(fill='x', pady=(10, 0))
        action_frame.columnconfigure(0, weight=1)
        action_frame.columnconfigure(1, weight=1)
        action_frame.columnconfigure(2, weight=1)

        clear_text_btn = ttk.Button(action_frame, text="🗑️ Clear All", command=self.clear_title_input)
        clear_text_btn.grid(row=0, column=0, sticky='ew', padx=(0, 4))

        self.generate_title_btn = ttk.Button(action_frame, text="✨ Generate Titles",
                                            command=self.start_enhanced_title_generation,
                                            style="Accent.TButton")
        self.generate_title_btn.grid(row=0, column=1, sticky='ew', padx=(2, 2))

        export_btn = ttk.Button(action_frame, text="💾 Export", command=self.export_titles_to_file)
        export_btn.grid(row=0, column=2, sticky='ew', padx=(4, 0))

        # Output Section
        output_card = ttk.LabelFrame(parent, text="📋 Generated Results", padding=CARD_PADDING)
        output_card.pack(fill='both', expand=True, pady=(0, SECTION_SPACING), padx=12)

        # Detection info
        info_frame = ttk.Frame(output_card)
        info_frame.pack(fill='x', pady=(0, 8))

        self.detected_lang_var = tk.StringVar(value="Language: Not detected")

        ttk.Label(info_frame, textvariable=self.detected_lang_var, style="Info.TLabel").pack(side='left')

        # Title output
        ttk.Label(output_card, text="Title:", style="Heading.TLabel").pack(anchor='w', pady=(0, 4))

        title_container = ttk.Frame(output_card)
        title_container.pack(fill='x', pady=(0, 8))
        title_container.columnconfigure(0, weight=1)
        title_container.columnconfigure(1, weight=0, minsize=70)

        self.generated_title = scrolledtext.ScrolledText(
            title_container, wrap=tk.WORD, height=2, font=('Segoe UI', 10, 'bold')
        )
        self.generated_title.grid(row=0, column=0, sticky='ew', padx=(0, 8))

        copy_title_btn = ttk.Button(title_container, text="Copy", command=self.copy_title,
                                   style="Small.TButton")
        copy_title_btn.grid(row=0, column=1, sticky='ew')

        # Subtitle output
        ttk.Label(output_card, text="Subtitle (5-10 words):", style="Heading.TLabel").pack(anchor='w', pady=(8, 4))

        subtitle_container = ttk.Frame(output_card)
        subtitle_container.pack(fill='x', pady=(0, 8))
        subtitle_container.columnconfigure(0, weight=1)
        subtitle_container.columnconfigure(1, weight=0, minsize=70)

        self.generated_subtitle = scrolledtext.ScrolledText(
            subtitle_container, wrap=tk.WORD, height=3, font=('Segoe UI', 9)
        )
        self.generated_subtitle.grid(row=0, column=0, sticky='ew', padx=(0, 8))

        copy_subtitle_btn = ttk.Button(subtitle_container, text="Copy", command=self.copy_subtitle,
                                      style="Small.TButton")
        copy_subtitle_btn.grid(row=0, column=1, sticky='ew')

        # Progress
        progress_frame = ttk.Frame(output_card)
        progress_frame.pack(fill='x', pady=(8, 0))

        self.title_progress = ttk.Progressbar(progress_frame, mode='indeterminate')
        self.title_progress.pack(fill='x', pady=(0, 6))

        self.title_status_var = tk.StringVar(value="Ready to generate titles from your content")
        status_label = ttk.Label(progress_frame, textvariable=self.title_status_var, style="Info.TLabel")
        status_label.pack(anchor='w')

        # Copy all and regenerate buttons
        final_button_frame = ttk.Frame(output_card)
        final_button_frame.pack(fill='x', pady=(8, 0))
        final_button_frame.columnconfigure(0, weight=1)
        final_button_frame.columnconfigure(1, weight=1)

        copy_all_btn = ttk.Button(final_button_frame, text="Copy Title & Subtitle",
                                 command=self.copy_both_titles, style="Accent.TButton")
        copy_all_btn.grid(row=0, column=0, sticky='ew', padx=(0, 4))

        regenerate_btn = ttk.Button(final_button_frame, text="Regenerate",
                                   command=self.regenerate_titles)
        regenerate_btn.grid(row=0, column=1, sticky='ew', padx=(4, 0))

    def start_enhanced_title_generation(self):
        """Enhanced title generation with all optimizations"""
        text_content = self.title_text_input.get(1.0, tk.END).strip()

        if not text_content:
            messagebox.showerror("Error", "Please provide text content (load file or paste text).")
            return

        if len(text_content.split()) < 10:
            messagebox.showerror("Error", "Text content too short. Please provide at least 10 words.")
            return

        if not self.get_available_keys('gemini'):
            messagebox.showerror("Error", "No available Gemini API keys. Please add one or wait for cooldown to end.")
            return

        self.generating_titles = True
        self.generate_title_btn.config(state='disabled')
        self.title_progress.start()
        self.title_status_var.set("Analyzing content and generating titles...")

        # Clear previous results
        self.generated_title.delete(1.0, tk.END)
        self.generated_subtitle.delete(1.0, tk.END)

        threading.Thread(target=self.enhanced_title_generation_worker, args=(text_content,), daemon=True).start()

    def enhanced_title_generation_worker(self, text_content):
        """Enhanced worker with language preference support."""
        try:
            try:
                import google.generativeai as genai
            except ImportError:
                raise Exception("Google Generative AI library not installed")

            # Gunakan preferensi bahasa
            detected_lang = self.get_language_preference(text_content)

            lang_display = {'id': 'Indonesian', 'en': 'English', 'es': 'Spanish', 'pt': 'Portuguese', 'ch': 'Chinese', 'unknown': 'Unknown/Mixed'}
            preference_info = f"Language: {lang_display.get(detected_lang, 'Unknown')} (Setting: {self.language_preference.get()})"
            self.root.after(0, lambda: self.detected_lang_var.set(preference_info))

            available_keys = self.get_available_keys('gemini')
            if not available_keys:
                raise ConnectionError("No available Gemini API keys.")

            last_error = None
            for i, key_info in enumerate(available_keys, 1):
                if not self.generating_titles: return

                api_key = key_info['key']
                self.log(f"Attempting title generation with Gemini API key #{i}...")

                try:
                    genai.configure(api_key=api_key)
                    model = genai.GenerativeModel('gemini-1.5-flash')

                    # Simplified prompt generation (no templates)
                    prompt = self.create_title_prompt_with_template(text_content, detected_lang, "auto")
                    response = model.generate_content(prompt)
                    result = self.parse_title_response_enhanced(response.text)

                    # Success, handle the result
                    self.handle_single_title_result(result, text_content)
                    return # Exit the loop and function on success

                except Exception as e:
                    last_error = e
                    error_text = str(e).lower()
                    self.log(f"✗ Gemini API key #{i} failed: {str(e)[:150]}")

                    if any(keyword in error_text for keyword in ["quota", "limit", "429"]):
                        self.log(f"Rate limit detected for key #{i}, setting cooldown.")
                        self.set_key_cooldown('gemini', api_key)

                    continue # Try the next key

            # If all keys failed, raise the last error
            if last_error:
                raise last_error

        except Exception as e:
            error_msg = f"Title generation failed: {str(e)}"
            self.root.after(0, lambda: messagebox.showerror("Error", error_msg))
            self.title_status_var.set("Title generation failed")
            self.log(f"Title generation error: {str(e)}")
        finally:
            self.generating_titles = False
            self.root.after(0, lambda: self.title_progress.stop())
            self.root.after(0, lambda: self.generate_title_btn.config(state='normal'))

    def save_language_preference(self, event=None):
        """Save language preference to config when it changes."""
        self.config['language_preference'] = self.language_preference.get()
        self.save_config()
        self.log(f"Language preference changed to: {self.language_preference.get()}")

    def create_language_tooltip(self, widget):
        """Create tooltip for language selection"""
        tooltip_text = """Language Detection Options:

• auto: Automatically detect language from text
• id: Force Indonesian processing
• en: Force English processing
• es: Force Spanish processing
• pt: Force Portuguese processing
• ch: Force Chinese processing"""

        self.create_tooltip(widget, tooltip_text)

    def get_language_preference(self, text_content=""):
        """Get language preference based on user selection or auto-detection"""
        preference = self.language_preference.get()

        if preference == "auto":
            # Gunakan deteksi otomatis existing
            detected = self.detect_language_cached(text_content) if text_content else "unknown"
            self.log(f"Auto-detected language: {detected}")
            return detected
        else:
            # Gunakan pilihan user
            self.log(f"Using user-selected language: {preference}")
            return preference

    def detect_language_cached(self, text):
        """Cached language detection for better performance"""
        if not text or len(text.strip()) < 10:
            return "unknown"

        # Create hash from first 200 characters for caching
        text_sample = text[:200].lower().strip()
        text_hash = hash(text_sample)

        if text_hash in self.lang_cache:
            return self.lang_cache[text_hash]

        result = self.detect_language_simple(text)
        self.lang_cache[text_hash] = result

        # Limit cache size to prevent memory issues
        if len(self.lang_cache) > 100:
            # Remove oldest entries
            keys_to_remove = list(self.lang_cache.keys())[:20]
            for key in keys_to_remove:
                del self.lang_cache[key]

        return result

    def process_large_text(self, text, max_chunk_size=2500):
        """Process large text by intelligent chunking"""
        if len(text) <= max_chunk_size:
            return text

        # Try to split by paragraphs first
        paragraphs = text.split('\n\n')
        if len(paragraphs) > 1:
            # Take first few paragraphs that fit within limit
            result = ""
            for para in paragraphs:
                if len(result + para) <= max_chunk_size:
                    result += para + "\n\n"
                else:
                    break
            if result:
                return result.strip() + "\n[...content continues...]"

        # Split by sentences as fallback
        sentences = re.split(r'[.!?]+', text)
        result = ""

        for sentence in sentences:
            if len(result + sentence) <= max_chunk_size:
                result += sentence + ". "
            else:
                break

        return result.strip() + "\n[...content continues...]" if result else text[:max_chunk_size] + "..."

    def api_call_with_retry(self, api_function, max_retries=3, base_delay=1):
        """API call with exponential backoff retry"""
        import time
        import random

        last_error = None

        for attempt in range(max_retries):
            try:
                return api_function()
            except Exception as e:
                last_error = e
                error_text = str(e).lower()

                # Don't retry on certain errors
                if any(keyword in error_text for keyword in ["unauthorized", "invalid", "403", "401"]):
                    raise e

                if attempt == max_retries - 1:
                    raise e

                # Exponential backoff with jitter
                wait_time = (base_delay * (2 ** attempt)) + random.uniform(0, 1)
                self.title_status_var.set(f"API error, retrying in {wait_time:.1f}s... (attempt {attempt + 2}/{max_retries})")
                time.sleep(wait_time)

        raise last_error


    def create_title_prompt_with_template(self, text_content, detected_lang, template_type):
        """Create a simplified, direct prompt for title generation with language preference."""

        # Process large text
        processed_text = self.process_large_text(text_content)

        # Gunakan preferensi bahasa
        final_lang = self.get_language_preference(text_content)

        if final_lang == "id":
            prompt = f"""TUGAS: Analisis konten berikut dan buat judul serta sub-judul yang relevan.

SYARAT WAJIB:
- Judul: 4-6 kata yang punchy, menarik, dan relevan dengan konten.
- Sub-judul: 5-10 kata yang memberikan detail atau konteks tambahan.
- Judul TIDAK BOLEH mengandung tanda baca (koma, titik, tanda seru, dll.).
- Bahasa: Gunakan Bahasa Indonesia yang natural dan modern.
- Fokus: Buat hook yang kuat di kalimat pertama untuk menarik perhatian berdasarkan isi teks.

KONTEN UNTUK DIANALISIS:
{processed_text}

FORMAT OUTPUT (WAJIB):
Title: [Judul 4-6 kata di sini]
Subtitle: [Sub-judul 5-10 kata di sini]

HASIL:"""
        elif final_lang == "es":
            prompt = f"""TAREA: Analiza el siguiente contenido y crea un título y un subtítulo relevantes.

REQUISITOS OBLIGATORIOS:
- Título: 4-6 palabras que sean impactantes, atractivas y relevantes para el contenido.
- Subtítulo: 5-10 palabras que proporcionen detalles o contexto adicional.
- El título NO DEBE contener ningún signo de puntuación (comas, puntos, signos de exclamación, etc.).
- Idioma: Usa un español natural y moderno.
- Enfoque: Crea un gancho fuerte en la primera oración para captar la atención en función del contenido del texto.

CONTENIDO A ANALIZAR:
{processed_text}

FORMATO DE SALIDA (OBLIGATORIO):
Title: [título de 4-6 palabras aquí]
Subtitle: [subtítulo de 5-10 palabras aquí]

RESULTADO:"""
        elif final_lang == "pt":
            prompt = f"""TAREFA: Analise o conteúdo a seguir e crie um título e um subtítulo relevantes.

REQUISITOS OBRIGATÓRIOS:
- Título: 4-6 palavras que sejam impactantes, envolventes e relevantes para o conteúdo.
- Subtítulo: 5-10 palavras que forneçam detalhes ou contexto adicionais.
- O título NÃO DEVE conter nenhuma pontuação (vírgulas, pontos, pontos de exclamação, etc.).
- Idioma: Use um português natural e moderno.
- Foco: Crie um gancho forte na primeira frase para chamar a atenção com base no conteúdo do texto.

CONTEÚDO PARA ANÁLISE:
{processed_text}

FORMATO DE SAÍDA (OBRIGATÓRIO):
Title: [título de 4-6 palavras aqui]
Subtitle: [subtítulo de 5-10 palavras aqui]

RESULTADO:"""
        elif final_lang == "ch":
            prompt = f"""任务：分析以下内容，并创建一个相关的标题和副标题。

强制性要求：
- 标题：4-6个词，有力、引人入胜且与内容相关。
- 副标题：5-10个词，提供额外的细节或背景。
- 标题不能包含任何标点符号（逗号、句号、感叹号等）。
- 语言：使用自然、现代的中文。
- 重点：第一句话要创建一个强有力的钩子，以根据文本内容吸引注意力。

待分析内容：
{processed_text}

输出格式（强制性）：
Title: [此处为4-6个词的标题]
Subtitle: [此处为5-10个词的副标题]

结果："""
        else:  # Default to English for 'en' or 'unknown'
            prompt = f"""TASK: Analyze the following content and create a relevant title and subtitle.

MANDATORY REQUIREMENTS:
- Title: 4-6 words that are punchy, engaging, and relevant to the content.
- Subtitle: 5-10 words that provide additional detail or context.
- The title must NOT contain any punctuation (commas, periods, exclamation marks, etc.).
- Language: Use natural, modern English.
- Focus: Create a strong hook in the first sentence to grab attention based on the content of the text.

CONTENT TO ANALYZE:
{processed_text}

OUTPUT FORMAT (MANDATORY):
Title: [4-6 word title here]
Subtitle: [5-10 word subtitle here]

RESULT:"""

        return prompt

    def export_titles_to_file(self):
        """Export generated titles to various formats"""
        title = self.generated_title.get(1.0, tk.END).strip()
        subtitle = self.generated_subtitle.get(1.0, tk.END).strip()

        if not title and not subtitle:
            messagebox.showwarning("Warning", "No titles to export.")
            return

        # File save dialog with format selection
        filetypes = [
            ("Text files", "*.txt"),
            ("JSON files", "*.json"),
            ("CSV files", "*.csv"),
            ("All files", "*.*")
        ]

        filename = filedialog.asksaveasfilename(
            title="Export Titles",
            filetypes=filetypes,
            defaultextension=".txt"
        )

        if not filename:
            return

        try:
            file_ext = os.path.splitext(filename)[1].lower()
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            if file_ext == '.json':
                export_data = {
                    "generated_at": timestamp,
                    "title": title,
                    "subtitle": subtitle,
                    "title_word_count": len(title.split()),
                    "subtitle_word_count": len(subtitle.split())
                }
                with open(filename, 'w', encoding='utf-8') as f:
                    json.dump(export_data, f, indent=2, ensure_ascii=False)

            elif file_ext == '.csv':
                with open(filename, 'w', encoding='utf-8', newline='') as f:
                    import csv
                    writer = csv.writer(f)
                    writer.writerow(["Type", "Content", "Word_Count", "Generated_At"])
                    writer.writerow(["Title", title, len(title.split()), timestamp])
                    writer.writerow(["Subtitle", subtitle, len(subtitle.split()), timestamp])

            else:  # .txt or other
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(f"Generated Titles - {timestamp}\n")
                    f.write("=" * 40 + "\n\n")
                    f.write(f"Title: {title}\n")
                    f.write(f"Subtitle: {subtitle}\n\n")
                    f.write(f"Word counts: Title ({len(title.split())} words), Subtitle ({len(subtitle.split())} words)\n")

            messagebox.showinfo("Success", f"Titles exported to:\n{filename}")

        except Exception as e:
            messagebox.showerror("Error", f"Failed to export titles:\n{str(e)}")

    def validate_generated_titles(self, title, subtitle):
        """Comprehensive validation of generated titles"""
        issues = []
        warnings = []

        # Word count validation
        title_words = len(title.split()) if title else 0
        if not (4 <= title_words <= 6):
            issues.append(f"Title has {title_words} words (must be 4-6)")

        subtitle_words = len(subtitle.split()) if subtitle else 0
        if not (5 <= subtitle_words <= 10):
            issues.append(f"Subtitle has {subtitle_words} words (must be 5-10)")

        # Punctuation check for title
        if title and any(p in title for p in string.punctuation):
             issues.append("Title contains punctuation, which is not allowed.")

        # Check for AI response artifacts
        ai_artifacts = [
            "here is", "here's", "the title", "the subtitle", "berikut adalah",
            "judul:", "sub judul:", "subtitle:"
        ]

        for artifact in ai_artifacts:
            if artifact.lower() in title.lower():
                issues.append("Title contains AI response artifacts")
            if artifact.lower() in subtitle.lower():
                issues.append("Subtitle contains AI response artifacts")

        # Check for empty or whitespace-only content
        if not title or not title.strip():
            issues.append("Title is empty")
        if not subtitle or not subtitle.strip():
            issues.append("Subtitle is empty")

        # Check for overly generic words
        generic_words = ["content", "konten", "video", "audio", "file", "text", "teks"]
        title_lower = title.lower() if title else ""
        subtitle_lower = subtitle.lower() if subtitle else ""

        if any(word in title_lower for word in generic_words):
            warnings.append("Title contains generic words that may be less engaging")

        # Check for all caps
        if title and title.isupper():
            warnings.append("Title is all caps (may appear as shouting)")

        return {
            'issues': issues,
            'warnings': warnings,
            'is_valid': len(issues) == 0
        }

    def display_validation_results(self, validation_result):
        """Display validation results to user"""
        if validation_result['issues']:
            issues_text = "\n".join([f"• {issue}" for issue in validation_result['issues']])
            messagebox.showerror("Validation Failed", f"Title generation has issues:\n\n{issues_text}")
            return False

        if validation_result['warnings']:
            warnings_text = "\n".join([f"• {warning}" for warning in validation_result['warnings']])
            self.log(f"Title validation warnings:\n{warnings_text}")

        return True

    def parse_title_response_enhanced(self, response_text):
        """Enhanced parsing for title and subtitle"""
        result = {'title': '', 'subtitle': ''}

        try:
            lines = response_text.strip().split('\n')

            for line in lines:
                line = line.strip()
                line = re.sub(r'[*`#"]', '', line)  # Remove markdown

                if line.lower().startswith('title:') or line.lower().startswith('judul:'):
                    colon_pos = line.find(':')
                    if colon_pos != -1:
                        result['title'] = line[colon_pos+1:].strip()
                elif line.lower().startswith('subtitle:') or line.lower().startswith('sub-title:') or line.lower().startswith('sub judul:'):
                    colon_pos = line.find(':')
                    if colon_pos != -1:
                        result['subtitle'] = line[colon_pos+1:].strip()

            return result

        except Exception as e:
            self.log(f"Error parsing enhanced title response: {e}")
            return {'title': '', 'subtitle': ''}

    def handle_single_title_result(self, result, text_content):
        """Handle single title generation result with validation"""
        if not result['title'] or not result['subtitle']:
            raise Exception("Generated titles are empty")

        # Validate results
        validation = self.validate_generated_titles(result['title'], result['subtitle'])

        if not validation['is_valid']:
            # Try to auto-fix common issues
            fixed_result = self.auto_fix_title_issues(result, validation['issues'])
            if fixed_result:
                result = fixed_result
                validation = self.validate_generated_titles(result['title'], result['subtitle'])

        # Update UI
        self.root.after(0, lambda: self.update_title_results_enhanced(result))

        # Display validation results
        self.root.after(100, lambda: self.display_validation_results(validation))

        # Auto-export if enabled
        if self.auto_export.get() and validation['is_valid']:
            self.root.after(200, self.auto_export_titles)

        self.title_status_var.set("Title generation completed!")

    def auto_fix_title_issues(self, result, issues):
        """Attempt to automatically fix common title issues"""
        fixed_result = result.copy()

        for issue in issues:
            if "words" in issue.lower() and "title" in issue.lower():
                # Try to fix word count issues
                title_words = fixed_result['title'].split()
                if len(title_words) > 6:
                    # Take first 6 meaningful words
                    fixed_result['title'] = ' '.join(title_words[:6])
                elif len(title_words) < 4:
                    # Can't easily fix this, let it fail validation
                    return None

            if "artifacts" in issue.lower():
                # Remove common AI artifacts
                artifacts_to_remove = ["here is", "here's", "the title", "berikut adalah", "title:", "judul:"]
                for artifact in artifacts_to_remove:
                    fixed_result['title'] = fixed_result['title'].replace(artifact, "").strip()
                    fixed_result['subtitle'] = fixed_result['subtitle'].replace(artifact, "").strip()

        return fixed_result

    def update_title_results_enhanced(self, result):
        """Enhanced UI update for title and subtitle"""
        try:
            # Update title
            self.generated_title.delete(1.0, tk.END)
            if result['title']:
                self.generated_title.insert(1.0, result['title'])

            # Update subtitle
            self.generated_subtitle.delete(1.0, tk.END)
            if result['subtitle']:
                self.generated_subtitle.insert(1.0, result['subtitle'])

            # Log results with enhanced info
            self.log("=" * 50)
            self.log("TITLE GENERATION COMPLETED")
            self.log(f"Title ({len(result['title'].split())} words): {result['title']}")
            self.log(f"Subtitle ({len(result['subtitle'].split())} words): {result['subtitle']}")
            self.log("=" * 50)

        except Exception as e:
            self.log(f"Error updating enhanced title results: {e}")

    def auto_export_titles(self):
        """Auto-export titles if option is enabled"""
        try:
            if not self.auto_export.get():
                return

            title = self.generated_title.get(1.0, tk.END).strip()
            subtitle = self.generated_subtitle.get(1.0, tk.END).strip()

            if not title or not subtitle:
                return

            # Create auto-export filename
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            auto_filename = f"generated_titles_{timestamp}.txt"

            output_folder = self.output_folder.get() or os.getcwd()
            export_path = os.path.join(output_folder, auto_filename)

            with open(export_path, 'w', encoding='utf-8') as f:
                f.write(f"Auto-Generated Titles - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write("=" * 50 + "\n\n")
                f.write(f"Title: {title}\n")
                f.write(f"Subtitle: {subtitle}\n\n")
                f.write(f"Word counts: Title ({len(title.split())} words), Subtitle ({len(subtitle.split())} words)\n")

            self.log(f"Auto-exported titles to: {export_path}")

        except Exception as e:
            self.log(f"Auto-export failed: {str(e)}")

    def regenerate_titles(self):
        """Regenerate titles with current settings"""
        if self.generating_titles:
            messagebox.showinfo("Info", "Title generation is already in progress.")
            return

        text_content = self.title_text_input.get(1.0, tk.END).strip()
        if not text_content:
            messagebox.showwarning("Warning", "No content to regenerate titles from.")
            return

        # Force regeneration by clearing cache for this content
        text_sample = text_content[:200].lower().strip()
        text_hash = hash(text_sample)
        if text_hash in self.title_cache:
            del self.title_cache[text_hash]

        self.start_enhanced_title_generation()

    def parse_srt_enhanced(self, file_path):
        """Enhanced SRT parsing with better error handling"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()

            # Remove SRT formatting and extract text only
            pattern = r"(\d+)\s+(\d{2}:\d{2}:\d{2},\d{3})\s+-->\s+(\d{2}:\d{2}:\d{2},\d{3})\s+([\s\S]*?)(?=\n\d+\n|\Z)"
            matches = re.findall(pattern, content)

            if matches:
                text_segments = [match[3].replace('\n', ' ').strip() for match in matches]
                return ' '.join(text_segments)
            else:
                # Fallback: treat as plain text
                return content

        except Exception as e:
            self.log(f"Error parsing SRT file: {e}")
            # Try reading as plain text
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    return f.read()
            except:
                raise Exception(f"Failed to read file: {e}")

    def get_cached_titles(self, text_content, template_type):
        """Check if we have cached titles for this content and template"""
        cache_key = hash(text_content[:500] + template_type)

        if cache_key in self.title_cache:
            cached_result = self.title_cache[cache_key]
            # Check if cache is still valid (less than 1 hour old)
            if datetime.now() - cached_result['timestamp'] < timedelta(hours=1):
                return cached_result['data']

        return None

    def cache_titles(self, text_content, template_type, result):
        """Cache generated titles"""
        cache_key = hash(text_content[:500] + template_type)

        self.title_cache[cache_key] = {
            'data': result,
            'timestamp': datetime.now()
        }

        # Limit cache size
        if len(self.title_cache) > 50:
            # Remove oldest entries
            oldest_keys = sorted(self.title_cache.keys(),
                               key=lambda k: self.title_cache[k]['timestamp'])[:10]
            for key in oldest_keys:
                del self.title_cache[key]

    def copy_title(self):
        """Copy title to clipboard"""
        try:
            title_text = self.generated_title.get(1.0, tk.END).strip()
            if title_text:
                self.root.clipboard_clear()
                self.root.clipboard_append(title_text)
                self.title_status_var.set("Title copied to clipboard!")
                self.log(f"Copied title: {title_text}")
            else:
                messagebox.showwarning("Warning", "No title to copy.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to copy title: {str(e)}")

    def copy_subtitle(self):
        """Copy subtitle to clipboard"""
        try:
            subtitle_text = self.generated_subtitle.get(1.0, tk.END).strip()
            if subtitle_text:
                self.root.clipboard_clear()
                self.root.clipboard_append(subtitle_text)
                self.title_status_var.set("Subtitle copied to clipboard!")
                self.log(f"Copied subtitle: {subtitle_text}")
            else:
                messagebox.showwarning("Warning", "No subtitle to copy.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to copy subtitle: {str(e)}")

    def copy_both_titles(self):
        """Copy both title and subtitle to clipboard"""
        try:
            title_text = self.generated_title.get(1.0, tk.END).strip()
            subtitle_text = self.generated_subtitle.get(1.0, tk.END).strip()

            if title_text or subtitle_text:
                combined_text = f"Title: {title_text}\nSubtitle: {subtitle_text}"
                self.root.clipboard_clear()
                self.root.clipboard_append(combined_text)
                self.title_status_var.set("Title & subtitle copied to clipboard!")
                self.log(f"Copied both titles: {title_text} | {subtitle_text}")
            else:
                messagebox.showwarning("Warning", "No titles to copy.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to copy titles: {str(e)}")

    def browse_title_input(self):
        """Browse for SRT or TXT file"""
        filetypes = [
            ("Text files", "*.srt *.txt"),
            ("SRT files", "*.srt"),
            ("Text files", "*.txt"),
            ("All files", "*.*")
        ]
        filename = filedialog.askopenfilename(title="Select SRT or TXT File", filetypes=filetypes)
        if filename:
            self.title_input_path.set(filename)

    def load_title_file(self):
        """Load content from selected file with enhanced error handling"""
        file_path = self.title_input_path.get()
        if not file_path or not os.path.exists(file_path):
            messagebox.showerror("Error", "Please select a valid file.")
            return

        try:
            file_ext = os.path.splitext(file_path)[1].lower()

            if file_ext == '.srt':
                # Use enhanced SRT parsing
                text_content = self.parse_srt_enhanced(file_path)
            else:
                # Load as plain text with encoding detection
                encodings = ['utf-8', 'utf-8-sig', 'latin-1', 'cp1252']
                text_content = None

                for encoding in encodings:
                    try:
                        with open(file_path, 'r', encoding=encoding) as f:
                            text_content = f.read()
                        break
                    except UnicodeDecodeError:
                        continue

                if text_content is None:
                    raise Exception("Could not decode file with any supported encoding")

            # Clear and load text
            self.title_text_input.delete(1.0, tk.END)
            self.title_text_input.insert(1.0, text_content)

            # Update language detection
            detected_lang = self.detect_language_cached(text_content)
            lang_display = {'id': 'Indonesian', 'en': 'English', 'unknown': 'Unknown/Mixed'}
            self.detected_lang_var.set(f"Language: {lang_display.get(detected_lang, 'Unknown')}")

            word_count = len(text_content.split())
            char_count = len(text_content)

            self.title_status_var.set(f"File loaded: {word_count} words, {char_count} characters")
            self.log(f"Loaded file: {os.path.basename(file_path)} ({word_count} words)")

        except Exception as e:
            error_msg = f"Failed to load file: {str(e)}"
            messagebox.showerror("Error", error_msg)
            self.log(f"File loading error: {error_msg}")

    def clear_title_input(self):
        """Clear all input fields and reset state"""
        self.title_text_input.delete(1.0, tk.END)
        self.title_input_path.set("")
        self.detected_lang_var.set("Language: Not detected")
        self.title_status_var.set("Ready to generate titles from your content")
        self.generated_title.delete(1.0, tk.END)
        self.generated_subtitle.delete(1.0, tk.END)

        # Clear relevant caches
        self.lang_cache.clear()
        self.title_cache.clear()

        self.log("Title generator input cleared and caches reset")

    def on_template_change(self, event=None):
        """Handle template selection change"""
        template = self.title_template.get()
        description = self.title_templates.get(template, "")
        if hasattr(self, 'template_desc_var'): # Check if widget exists
            self.template_desc_var.set(description)

    def stop_title_generation(self):
        """Stop ongoing title generation"""
        self.generating_titles = False
        self.title_status_var.set("Stopping title generation...")

    def get_content_statistics(self, text_content):
        """Get detailed statistics about content"""
        stats = {
            'word_count': len(text_content.split()),
            'char_count': len(text_content),
            'sentence_count': len(re.split(r'[.!?]+', text_content)),
            'paragraph_count': len([p for p in text_content.split('\n\n') if p.strip()]),
            'avg_word_length': sum(len(word) for word in text_content.split()) / len(text_content.split()) if text_content.split() else 0
        }
        return stats

    def log_content_analysis(self, text_content, detected_lang):
        """Log detailed content analysis"""
        stats = self.get_content_statistics(text_content)

        self.log("CONTENT ANALYSIS:")
        self.log(f"  Language: {detected_lang}")
        self.log(f"  Words: {stats['word_count']}")
        self.log(f"  Characters: {stats['char_count']}")
        self.log(f"  Sentences: {stats['sentence_count']}")
        self.log(f"  Avg word length: {stats['avg_word_length']:.1f}")

    # ===================================================================
    # END: METHODS FROM 'update smart title tab.txt'
    # ===================================================================

    def create_tooltip(self, widget, text):
        """Create tooltip for widgets dengan path yang panjang"""
        tooltip = None
        def enter(event):
            nonlocal tooltip
            x = y = 0
            x, y, cx, cy = widget.bbox("insert")
            x += widget.winfo_rootx() + 25
            y += widget.winfo_rooty() + 20
            tooltip = tk.Toplevel(widget)
            tooltip.wm_overrideredirect(True)
            tooltip.wm_geometry(f"+{x}+{y}")
            label = tk.Label(tooltip, text=text, justify='left',
                             relief='solid', borderwidth=1,
                             font=("Segoe UI", 8, "normal"))
            label.pack(ipadx=1)
        def leave(event):
            nonlocal tooltip
            if tooltip:
                tooltip.destroy()
                tooltip = None
        widget.bind("<Enter>", enter)
        widget.bind("<Leave>", leave)

    def browse_file(self):
        filetypes = [("Audio files", "*.mp3 *.wav *.m4a *.flac *.aac *.ogg"), ("All files", "*.*")]
        filename = filedialog.askopenfilename(title="Select Audio File", filetypes=filetypes)
        if filename:
            self.file_path.set(filename)
            self.update_file_info(filename)
            self.create_tooltip(self.file_info_label, filename)

    def update_file_info(self, filename):
        try:
            file_size = os.path.getsize(filename) / (1024 * 1024)
            duration = self.get_audio_duration(filename)
            base_name = os.path.basename(filename)

            display_name = base_name if len(base_name) <= 40 else base_name[:37] + "..."
            info_text = f"{display_name} ({file_size:.1f}MB, {duration:.1f}s)" if duration > 0 else f"{display_name} ({file_size:.1f}MB)"
            self.file_info_var.set(info_text)
            self.status_var.set("File selected - Ready to process")
        except Exception as e:
            self.file_info_var.set(f"Error reading file info: {str(e)}")

    def browse_video_file(self):
        filetypes = [("Video files", "*.mp4 *.mkv *.mov *.avi *.webm *.flv"), ("All files", "*.*")]
        filename = filedialog.askopenfilename(title="Select Video File", filetypes=filetypes)
        if filename:
            self.video_path.set(filename)
            base_name = os.path.splitext(os.path.basename(filename))[0]
            output_name = f"{base_name}_extracted.mp3"
            output_dir = os.path.dirname(filename)
            self.extract_output_path.set(os.path.join(output_dir, output_name))

    def browse_extract_output(self):
        filename = filedialog.asksaveasfilename(
            title="Save Audio As",
            defaultextension=".mp3",
            filetypes=[("MP3 files", "*.mp3"), ("All files", "*.*")]
        )
        if filename:
            self.extract_output_path.set(filename)

    def browse_output_folder(self):
        folder = filedialog.askdirectory(title="Select Output Folder")
        if folder:
            self.output_folder.set(folder)
            self.config['output_folder'] = folder
            self.save_config()

    def add_api_key(self, api_type):
        entry = getattr(self, f"{api_type}_key_entry")
        key_list = self.config[f"{api_type}_keys"]
        key = entry.get().strip()

        if not key:
            messagebox.showwarning("Warning", "Please enter an API key.")
            return

        if any(d.get('key') == key for d in key_list):
            messagebox.showwarning("Warning", "This API key already exists.")
            return

        key_list.append({"key": key, "cooldown_until": None})
        entry.delete(0, tk.END)
        self.save_config()
        self.refresh_api_lists()
        messagebox.showinfo("Success", f"{api_type.capitalize()} API key added successfully!")

    def delete_api_key(self, api_type):
        listbox = getattr(self, f"{api_type}_listbox")
        selection_indices = listbox.curselection()

        if not selection_indices:
            messagebox.showwarning("Warning", "Please select a key to delete.")
            return

        if messagebox.askyesno("Confirm", "Are you sure you want to delete this API key?"):
            key_index = selection_indices[0]
            del self.config[f"{api_type}_keys"][key_index]
            self.save_config()
            self.refresh_api_lists()

    def clear_all_keys(self, api_type):
        if messagebox.askyesno("Confirm", f"Are you sure you want to delete all {api_type} keys?"):
            self.config[f"{api_type}_keys"] = []
            self.save_config()
            self.refresh_api_lists()

    def get_available_keys(self, api_type):
        """Mendapatkan kunci API yang tersedia (tidak dalam cooldown)"""
        available_keys = []
        now = datetime.now()
        config_changed = False

        key_list = self.config.get(f"{api_type}_keys", [])

        for key_info in key_list:
            cooldown = key_info.get("cooldown_until")
            if cooldown:
                try:
                    if isinstance(cooldown, str):
                        cooldown_time = datetime.fromisoformat(cooldown)
                    else:
                        key_info["cooldown_until"] = None
                        config_changed = True
                        available_keys.append(key_info)
                        continue

                    if now >= cooldown_time:
                        key_info["cooldown_until"] = None
                        config_changed = True
                        available_keys.append(key_info)
                        self.log(f"API key {key_info['key'][:8]}... cooldown expired, reactivated")
                    else:
                        remaining = cooldown_time - now
                        self.log(f"API key {key_info['key'][:8]}... still in cooldown ({remaining.days} days remaining)")
                except (ValueError, TypeError) as e:
                    self.log(f"Error parsing cooldown time for key {key_info['key'][:8]}...: {e}")
                    key_info["cooldown_until"] = None
                    config_changed = True
                    available_keys.append(key_info)
            else:
                available_keys.append(key_info)

        if config_changed:
            self.save_config()
            self.root.after(100, self.refresh_api_lists)

        return available_keys

    def set_key_cooldown(self, api_type, key_to_cool):
        """Set cooldown untuk API key yang gagal"""
        try:
            key_list = self.config.get(f"{api_type}_keys", [])
            key_found = False

            for key_info in key_list:
                if key_info.get("key") == key_to_cool:
                    if api_type == 'gemini':
                        cooldown_delta = timedelta(hours=24)
                        cooldown_msg = "24 hours"
                    else:
                        cooldown_delta = timedelta(days=30)
                        cooldown_msg = "30 days"

                    cooldown_end = datetime.now() + cooldown_delta
                    key_info["cooldown_until"] = cooldown_end.isoformat()
                    key_found = True
                    self.log(f"API key {key_to_cool[:8]}... set to cooldown for {cooldown_msg} (until {cooldown_end.strftime('%Y-%m-%d %H:%M')})")
                    break

            if not key_found:
                self.log(f"Warning: API key {key_to_cool[:8]}... not found in config")
                return

            self.save_config()
            self.root.after(100, self.refresh_api_lists)

        except Exception as e:
            self.log(f"Error setting cooldown for key {key_to_cool[:8]}...: {e}")

    def refresh_api_lists(self):
        """Refresh tampilan daftar API key dengan status cooldown"""
        for api_type in ['gemini', 'elevenlabs']:
            listbox_attr = f"{api_type}_listbox"
            if hasattr(self, listbox_attr):
                listbox = getattr(self, listbox_attr)
                if listbox and listbox.winfo_exists():
                    key_list = self.config.get(f"{api_type}_keys", [])
                    listbox.delete(0, tk.END)

                    now = datetime.now()
                    for i, key_info in enumerate(key_list):
                        try:
                            key = key_info.get("key", "")
                            cooldown = key_info.get("cooldown_until")

                            if not key:
                                continue

                            masked_key = f"{key[:8]}...{key[-8:]}" if len(key) > 16 else key[:12] + "..."

                            status = "Active"
                            if cooldown:
                                try:
                                    if isinstance(cooldown, str):
                                        cooldown_time = datetime.fromisoformat(cooldown)
                                        if now < cooldown_time:
                                            days_left = (cooldown_time - now).days
                                            hours_left = (cooldown_time - now).seconds // 3600
                                            if days_left > 0:
                                                status = f"Cooldown ({days_left}d remaining)"
                                            else:
                                                status = f"Cooldown ({hours_left}h remaining)"
                                        else:
                                            key_info["cooldown_until"] = None
                                            self.save_config()
                                            status = "Active"
                                except (ValueError, TypeError):
                                    key_info["cooldown_until"] = None
                                    self.save_config()
                                    status = "Active"

                            listbox.insert(tk.END, f"{i+1}. {masked_key} ({status})")

                        except Exception as e:
                            self.log(f"Error displaying key {i+1}: {e}")
                else:
                    pass

    def validate_api_keys_on_startup(self):
        """Validasi dan bersihkan API keys yang rusak saat startup"""
        config_changed = False

        for api_type in ['gemini_keys', 'elevenlabs_keys']:
            key_list = self.config.get(api_type, [])
            valid_keys = []

            for key_info in key_list:
                if isinstance(key_info, dict) and 'key' in key_info:
                    if key_info['key'] and key_info['key'].strip():
                        cooldown = key_info.get('cooldown_until')
                        if cooldown:
                            try:
                                if isinstance(cooldown, str):
                                    datetime.fromisoformat(cooldown)
                                else:
                                    key_info['cooldown_until'] = None
                                    config_changed = True
                            except (ValueError, TypeError):
                                key_info['cooldown_until'] = None
                                config_changed = True

                        valid_keys.append(key_info)

                    else:
                        config_changed = True
                        self.log(f"Removed empty API key from {api_type}")
                else:
                    config_changed = True
                    self.log(f"Removed invalid API key structure from {api_type}")

            if len(valid_keys) != len(key_list):
                self.config[api_type] = valid_keys
                config_changed = True

        if config_changed:
            self.save_config()
            self.log("API key configuration cleaned up")

    def start_audio_extraction(self):
        if not self.video_path.get() or not os.path.exists(self.video_path.get()):
            messagebox.showerror("Error", "Please select a valid video file.")
            return
        if not self.extract_output_path.get():
            messagebox.showerror("Error", "Please specify an output path.")
            return

        self.extracting = True
        self.extract_btn.config(state='disabled')
        self.extract_stop_btn.config(state='normal')

        self.extract_progress.stop()
        self.extract_progress['value'] = 0
        self.extract_progress['mode'] = 'determinate'

        self.extract_status_var.set("Starting audio extraction...")

        threading.Thread(target=self.extract_audio, daemon=True).start()

    def stop_audio_extraction(self):
        self.extracting = False
        self.extract_status_var.set("Stopping extraction...")

    def extract_audio(self):
        """Modified version using dynamic FFmpeg path for video extraction"""
        total_duration = 0
        try:
            input_file = self.video_path.get()
            output_file = self.extract_output_path.get()

            ffmpeg_cmd, _ = self.get_ffmpeg_command()

            total_duration = self.get_audio_duration(input_file)
            if total_duration > 0:
                self.extract_progress['maximum'] = total_duration
            else:
                self.extract_progress['mode'] = 'indeterminate'
                self.extract_progress.start()

            os.makedirs(os.path.dirname(output_file), exist_ok=True)

            format_codecs = {"mp3": "libmp3lame", "wav": "pcm_s16le", "flac": "flac", "aac": "aac", "ogg": "libvorbis"}
            codec = format_codecs.get(self.audio_format.get(), "copy")

            cmd = [ffmpeg_cmd, "-y", "-i", input_file, "-vn", "-acodec", codec,
                   "-b:a", self.bitrate.get(), "-ar", self.sample_rate.get(),
                   "-af", f"volume={self.volume.get()}", output_file]

            self.extract_log("Starting extraction...")
            self.extract_log(f"Command: {' '.join(cmd)}")

            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace', creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)

            time_regex = re.compile(r"time=(\d{2}):(\d{2}):(\d{2})\.(\d{2})")

            for line in iter(process.stderr.readline, ''):
                if not self.extracting:
                    process.terminate()
                    break

                self.extract_log(line.strip())

                match = time_regex.search(line)
                if match and total_duration > 0:
                    h, m, s, ms = map(int, match.groups())
                    current_time = h * 3600 + m * 60 + s + ms / 100

                    self.extract_progress['value'] = current_time
                    percent = (current_time / total_duration) * 100
                    self.extract_status_var.set(f"Extracting... {percent:.1f}% complete")
                    self.root.update_idletasks()

            stdout, stderr = process.communicate()

            if not self.extracting:
                self.extract_status_var.set("Extraction stopped by user")
                self.extract_log("Process terminated by user.")
                return

            if process.returncode == 0:
                self.extract_progress['value'] = total_duration if total_duration > 0 else 100
                self.extract_status_var.set("Audio extraction completed successfully!")
                self.extract_log("Extraction completed successfully")
                self.extract_log(f"Output saved to: {output_file}")
                messagebox.showinfo("Success", f"Audio extracted successfully!\n\nOutput: {output_file}")
            else:
                self.extract_status_var.set("Extraction failed")
                self.extract_log(f"FFmpeg error: {stderr}")
                messagebox.showerror("Error", f"Extraction failed:\n{stderr[:200]}")

        except Exception as e:
            self.extract_log(f"Exception occurred: {e}")
            self.extract_status_var.set("Extraction failed with exception")
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
        finally:
            self.extracting = False
            self.extract_btn.config(state='normal')
            self.extract_stop_btn.config(state='disabled')
            self.extract_progress.stop()
            self.extract_progress['mode'] = 'determinate'

    def extract_log(self, message):
        if hasattr(self, 'extract_log_text') and self.extract_log_text.winfo_exists():
            self.extract_log_text.insert(tk.END, f"{message}\n")
            self.extract_log_text.see(tk.END)
            self.root.update_idletasks()

    def clear_extract_log(self):
        if hasattr(self, 'extract_log_text') and self.extract_log_text.winfo_exists():
            self.extract_log_text.delete(1.0, tk.END)

    def setup_temp_dir(self):
        if not self.temp_dir or not os.path.exists(self.temp_dir):
            self.temp_dir = tempfile.mkdtemp(prefix="audio_pipeline_")
            self.log(f"Created temp directory: {self.temp_dir}")

    def cleanup_temp_dir(self):
        if self.temp_dir and os.path.exists(self.temp_dir):
            try:
                import shutil
                shutil.rmtree(self.temp_dir)
                self.log(f"Cleaned up temp directory: {self.temp_dir}")
                self.temp_dir = None
            except Exception as e:
                self.log(f"Error cleaning temp directory: {e}")

    def get_temp_file(self, suffix=""):
        self.setup_temp_dir()
        temp_file = tempfile.NamedTemporaryFile(delete=False, dir=self.temp_dir, suffix=suffix)
        self.temp_files.append(temp_file.name)
        temp_file.close()
        return temp_file.name

    def log(self, message):
        if hasattr(self, 'log_text') and self.log_text.winfo_exists():
            self.log_text.insert(tk.END, f"{message}\n")
            self.log_text.see(tk.END)
            self.root.update_idletasks()

    def clear_log(self):
        if hasattr(self, 'log_text') and self.log_text.winfo_exists():
            self.log_text.delete(1.0, tk.END)

    def clear_temp_files(self):
        count = 0
        for f in self.temp_files:
            try:
                if os.path.exists(f):
                    os.remove(f)
                    count += 1
            except Exception as e:
                self.log(f"Error deleting temp file {f}: {e}")

        self.temp_files.clear()
        self.cleanup_temp_dir()

        if count > 0:
            self.log(f"Cleared {count} temporary files")
            messagebox.showinfo("Success", f"Cleared {count} temporary files")
        else:
            messagebox.showinfo("Info", "No temporary files to clear")

    def get_output_path(self, filename):
        folder = self.output_folder.get()
        if not folder:
            base_input = self.file_path.get()
            folder = os.path.dirname(base_input) if base_input else os.getcwd()
        return os.path.join(folder, filename)

    def update_voice_history(self, voice_id):
        """Update and save the list of last used voice IDs."""
        if not voice_id or not voice_id.strip():
            return
        try:
            history = self.config.get("last_used_voices", [])

            # Remove ID if it exists, to move it to the front
            if voice_id in history:
                history.remove(voice_id)

            # Add the new ID to the front of the list
            history.insert(0, voice_id)

            # Trim history to the last 3 unique IDs
            self.config['last_used_voices'] = history[:3]
            self.save_config()

            # Schedule the UI to be refreshed on the main thread
            self.root.after(100, self.refresh_voice_history_ui)

        except Exception as e:
            self.log(f"Error updating voice history: {e}")

    def update_gemini_voice_history(self, voice_name):
        """Update and save the list of last used Gemini voice names."""
        if not voice_name or not voice_name.strip():
            return
        try:
            history = self.config.get("last_used_gemini_voices", [])
            if voice_name in history:
                history.remove(voice_name)
            history.insert(0, voice_name)
            self.config['last_used_gemini_voices'] = history[:3]
            self.save_config()
            self.root.after(100, self.refresh_gemini_voice_history_ui)
        except Exception as e:
            self.log(f"Error updating Gemini voice history: {e}")

    def start_processing(self):
        provider = self.tts_provider.get()
        if provider == 'elevenlabs':
            voice_to_process = self.voice_id.get()
            if not voice_to_process:
                messagebox.showerror("Error", "Please provide an ElevenLabs Voice ID.")
                return
        else:  # gemini
            voice_to_process = self.gemini_voice_name.get()
            if not voice_to_process:
                messagebox.showerror("Error", "Please provide a Gemini Voice Name.")
                return

        if not self.file_path.get() or not os.path.exists(self.file_path.get()):
            messagebox.showerror("Error", "Please select a valid audio file.")
            return

        if not self.get_available_keys('gemini'):
            messagebox.showerror("Error", "No available Gemini API keys. Please add one or wait for cooldown to end.")
            return

        if not self.get_available_keys('elevenlabs'):
            messagebox.showerror("Error", "No available ElevenLabs API keys. Please add one or wait for cooldown to end.")
            return

        self.processing = True
        self.process_btn.config(state='disabled')
        self.stop_btn.config(state='normal')
        self.progress.start()
        self.status_var.set("Starting audio processing pipeline...")

        # Run history update and pipeline in the background
        threading.Thread(target=self.process_pipeline_with_history, args=(voice_to_process,), daemon=True).start()

    def process_pipeline_with_history(self, voice_to_process):
        """Wrapper to update history before running the main pipeline."""
        if self.tts_provider.get() == 'elevenlabs':
            self.update_voice_history(voice_to_process)
        else:
            self.update_gemini_voice_history(voice_to_process)
        self.process_pipeline()

    def stop_processing(self):
        self.processing = False
        self.status_var.set("Stopping processing...")

    def process_pipeline(self):
        try:
            self.setup_temp_dir()
            input_file = self.file_path.get()

            self.status_var.set("Step 1/3: Converting speech to text...")
            self.log("=" * 60 + "\nSTARTING AUDIO PROCESSING PIPELINE\n" + "=" * 60)

            transcript_file = self.speech_to_text(input_file)
            if not self.processing: raise InterruptedError("Processing stopped by user")

            self.status_var.set("Step 2/3: Rephrasing text with AI...")
            rephrased_file = self.rephrase_text(transcript_file)
            if not self.processing: raise InterruptedError("Processing stopped by user")

            self.status_var.set("Step 3/3: Converting text to speech...")
            output_audio, speed_factor = self.text_to_speech(rephrased_file, input_file)

            # Post-VO: Generate ASS auto-caption from final VO (no JSON persisted)
            caption_ass_path = None
            if self.generate_ass_from_final_vo.get() and self.processing:
                try:
                    self.status_var.set("Post-VO: Transcribing final VO (word-level)...")
                    self.log("Starting post-VO STT (word-level) for auto-caption...")
                    result = self.speech_to_text_get_words(output_audio)
                    words = result.get('words', []) if result else []
                    if not words:
                        raise Exception("No word-level timestamps returned")
                    base_name = os.path.splitext(os.path.basename(output_audio))[0]
                    caption_ass_path = self.get_output_path(f"{base_name}_caption.ass")
                    self.generate_ass_from_words(
                        words,
                        caption_ass_path,
                        fontname="Montserrat",
                        fontsize=56,
                        playres_x=1080,
                        playres_y=1920,
                        max_chars_per_line=36,
                        gap_newline_sec=0.45,
                        min_cs=1,
                    )
                    self.log(f"✓ Generated ASS from final VO: {caption_ass_path}")
                except Exception as e:
                    self.log(f"Post-VO auto-caption failed (continuing): {e}")

            if self.processing:
                self.status_var.set("Processing completed successfully!")
                self.log("=" * 60 + "\nPROCESSING COMPLETED SUCCESSFULLY!\n" + f"Final output: {output_audio}\n" + "=" * 60)

                success_message = f"Audio processing completed!\n\nOutput file: {os.path.basename(output_audio)}\nLocation: {output_audio}"
                if caption_ass_path:
                    success_message += f"\nCaption ASS: {os.path.basename(caption_ass_path)}\nASS Path: {caption_ass_path}"

                if speed_factor < 0.9:
                    warning = f"\n\nWarning: Audio was slowed down significantly (factor: {speed_factor:.2f}). The voice may sound too slow."
                    self.log(warning.strip())
                    success_message += warning
                elif speed_factor > 1.3:
                    warning = f"\n\nWarning: Audio was sped up significantly (factor: {speed_factor:.2f}). The voice may sound too fast."
                    self.log(warning.strip())
                    success_message += warning

                messagebox.showinfo("Success", success_message)

        except InterruptedError:
            self.status_var.set("Processing stopped by user")
            self.log("Processing interrupted by user")
        except Exception as e:
            self.status_var.set("Processing failed!")
            self.log(f"ERROR: {e}")
            messagebox.showerror("Error", f"Processing failed:\n\n{str(e)}")
        finally:
            self.processing = False
            self.process_btn.config(state='normal')
            self.stop_btn.config(state='disabled')
            self.progress.stop()
            self.cleanup_temp_dir()

    def speech_to_text(self, audio_file):
        """Convert audio to text using ElevenLabs STT with API rotation."""
        self.log("Starting Speech-to-Text conversion...")

        duration = self.get_audio_duration(audio_file)
        file_size = os.path.getsize(audio_file)

        self.log(f"Audio duration: {duration:.1f} seconds")
        self.log(f"File size: {file_size / (1024*1024):.1f} MB")

        # No limits - process any size audio
        # Large files will be handled by the API automatically

        temp_flac = self.get_temp_file(suffix=".flac")
        self.log("Converting audio to FLAC format...")
        self.convert_to_flac(audio_file, temp_flac)

        available_keys = self.get_available_keys('elevenlabs')
        self.log(f"Found {len(available_keys)} available ElevenLabs API keys for STT")

        if not available_keys:
            raise ConnectionError("No available ElevenLabs STT API keys. All keys may be in cooldown.")

        last_error = None
        for i, key_info in enumerate(available_keys, 1):
            if not self.processing:
                return None

            api_key = key_info['key']

            try:
                self.log(f"Attempting STT with ElevenLabs API key #{i}/{len(available_keys)}...")
                transcript_data = self.elevenlabs_stt(temp_flac, api_key)

                if not transcript_data or 'text' not in transcript_data:
                    raise Exception("Invalid STT response: missing text field")

                if not transcript_data['text'].strip():
                    raise Exception("STT returned empty transcript")

                base_name = os.path.splitext(os.path.basename(audio_file))[0].replace('_transcript', '')
                srt_file = self.get_output_path(f"{base_name}_transcript.srt")

                try:
                    alignment_data = transcript_data.get('alignment', {}).get('characters', [])
                    if alignment_data:
                        self.log("Using character-level alignment data")
                        self.create_srt_from_characters(alignment_data, transcript_data['text'], duration, srt_file)
                    else:
                        words_data = transcript_data.get('words', [])
                        if words_data:
                            self.log("Using word-level timing data")
                            self.create_srt_file_safe(words_data, transcript_data['text'], duration, srt_file)
                        else:
                            self.log("No timing data available, creating simple SRT")
                            self.create_simple_srt_file(transcript_data['text'], duration, srt_file)

                except Exception as srt_error:
                    self.log(f"SRT creation error: {srt_error}, falling back to simple format")
                    self.create_simple_srt_file(transcript_data['text'], duration, srt_file)

                self.log(f"✓ Speech-to-Text completed successfully with API key #{i}")
                self.log(f"✓ Transcript saved as: {srt_file}")
                self.log(f"Transcript length: {len(transcript_data['text'])} characters")
                return srt_file

            except Exception as e:
                last_error = e
                error_text = str(e).lower()
                self.log(f"✗ STT API key #{i} failed: {str(e)}")

                if any(keyword in error_text for keyword in ["rate limit", "quota", "limit exceeded", "429"]):
                    self.log(f"Rate limit detected for STT API key #{i}, setting cooldown...")
                    self.set_key_cooldown('elevenlabs', api_key)
                elif any(keyword in error_text for keyword in ["unauthorized", "invalid", "403", "401"]):
                    self.log(f"Authentication error for STT API key #{i}")
                elif "timeout" in error_text:
                    self.log(f"Timeout error for STT API key #{i}")

                continue

        error_msg = f"All {len(available_keys)} available ElevenLabs STT API keys failed."
        if last_error:
            error_msg += f" Last error: {str(last_error)}"
        raise ConnectionError(error_msg)

    def elevenlabs_stt(self, audio_file, api_key, request_words: bool = False):
        url = "https://api.elevenlabs.io/v1/speech-to-text"
        headers = {"xi-api-key": api_key}

        stt_models = ['scribe_v1', 'scribe_v1_experimental']

        for model_id in stt_models:
            try:
                data = {'model_id': model_id}
                if request_words:
                    # Request word-level timestamps when available
                    data['timestamps_granularity'] = 'word'

                with open(audio_file, 'rb') as f:
                    files = {
                        'file': (os.path.basename(audio_file), f, 'audio/flac')
                    }

                    self.log(f"Trying STT model: {model_id}")
                    response = requests.post(
                        url,
                        headers=headers,
                        files=files,
                        data=data,
                        timeout=180
                    )

                self.log(f"STT API Response Status: {response.status_code}")

                if response.status_code == 200:
                    result = response.json()
                    self.log(f"STT Success with model {model_id}: Transcribed {len(result.get('text', ''))} characters")
                    return result
                elif response.status_code == 400:
                    error_detail = response.json() if response.headers.get('content-type', '').startswith('application/json') else response.text
                    if isinstance(error_detail, dict) and 'invalid_model_id' in str(error_detail):
                        self.log(f"Model {model_id} not available, trying next model...")
                        continue
                    else:
                        raise Exception(f"STT API error ({response.status_code}): {response.text}")
                else:
                    error_detail = response.text[:500] if len(response.text) > 500 else response.text
                    self.log(f"STT API Error Detail: {error_detail}")
                    raise Exception(f"STT API error ({response.status_code}): {response.text}")

            except requests.exceptions.Timeout:
                raise Exception("STT API request timeout (180s)")
            except requests.exceptions.RequestException as e:
                raise Exception(f"STT API network error: {str(e)}")
            except Exception as e:
                if "STT API error" in str(e):
                    raise
                else:
                    if "invalid_model_id" not in str(e):
                        raise Exception(f"STT processing error: {str(e)}")

        raise Exception(f"All STT models failed. Available models may have changed. Last tried: {stt_models}")

    def rephrase_text(self, srt_file):
        try:
            import google.generativeai as genai
        except ImportError:
            raise Exception("Google Generative AI library not installed")

        self.log("Starting text rephrasing with Gemini AI...")
        segments = self.parse_srt(srt_file)
        self.log(f"Found {len(segments)} text segments to rephrase.")

        available_keys = self.get_available_keys('gemini')
        for i, key_info in enumerate(available_keys, 1):
            if not self.processing: return None
            api_key = key_info['key']
            try:
                self.log(f"Attempting rephrasing with Gemini API key #{i}...")
                genai.configure(api_key=api_key)
                model = genai.GenerativeModel('gemini-1.5-flash')

                base_name = os.path.splitext(os.path.basename(srt_file))[0].replace('_transcript', '')
                output_srt = self.get_output_path(f"{base_name}_rephrased.srt")
                output_txt = self.get_temp_file(suffix="_rephrased.txt")

                output_lines_srt, output_lines_txt = [], []
                total_original, total_rephrased = 0, 0

                for seg in segments:
                    if not self.processing: return None
                    original_count = len(seg["text"].split())
                    total_original += original_count
                    self.log(f"  Rephrasing segment {seg['id']} ({original_count} words)...")
                    rephrased = self.rephrase_with_gemini(model, seg["text"], original_count)
                    rephrased_count = len(rephrased.split())
                    total_rephrased += rephrased_count
                    output_lines_srt.extend([str(seg["id"]), f"{seg['start']} --> {seg['end']}", rephrased, ""])
                    output_lines_txt.append(rephrased)

                with open(output_srt, 'w', encoding='utf-8') as f: f.write("\n".join(output_lines_srt))
                with open(output_txt, 'w', encoding='utf-8') as f: f.write(" ".join(output_lines_txt))

                self.log_word_count_summary(total_original, total_rephrased)
                self.log(f"✓ Rephrased SRT: {output_srt}")
                return output_txt
            except Exception as e:
                error_text = str(e).lower()
                if "quota" in error_text or "limit" in error_text:
                    self.set_key_cooldown('gemini', api_key)
                self.log(f"✗ Gemini API key #{i} failed: {str(e)[:100]}")
        raise ConnectionError("All available Gemini API keys failed for text rephrasing")

    def elevenlabs_text_to_speech(self, text_file, reference_audio):
        """Convert text to speech using ElevenLabs TTS with API rotation."""
        self.log("Starting ElevenLabs Text-to-Speech conversion...")

        try:
            with open(text_file, 'r', encoding='utf-8') as f:
                text_content = f.read().strip()
        except Exception as e:
            raise Exception(f"Failed to read text file: {str(e)}")

        if not text_content:
            raise ValueError("Input text file is empty")

        lang_code = self.get_language_preference(text_content)
        self.log(f"ElevenLabs TTS: Generating speech for language '{lang_code}'.")

        self.log(f"Text length: {len(text_content)} characters")

        payload = {
            "text": text_content,
            "model_id": self.model_id.get(),
            "voice_settings": {
                "stability": 0.5,
                "similarity_boost": 0.5,
                "style": 0.0,
                "use_speaker_boost": True
            }
        }

        voice_id = self.voice_id.get()
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"

        available_keys = self.get_available_keys('elevenlabs')
        self.log(f"Found {len(available_keys)} available ElevenLabs API keys for TTS")

        if not available_keys:
            raise ConnectionError("No available ElevenLabs TTS API keys. All keys may be in cooldown.")

        last_error = None
        for i, key_info in enumerate(available_keys, 1):
            if not self.processing:
                return None

            api_key = key_info['key']

            headers = {
                "Accept": "audio/mpeg",
                "Content-Type": "application/json",
                "xi-api-key": api_key
            }

            try:
                self.log(f"Attempting TTS with ElevenLabs API key #{i}/{len(available_keys)}...")

                response = requests.post(url, json=payload, headers=headers, timeout=180)

                if response.status_code == 200:
                    temp_audio = self.get_temp_file(suffix=".mp3")
                    with open(temp_audio, 'wb') as f:
                        f.write(response.content)

                    audio_size = os.path.getsize(temp_audio)
                    if audio_size < 1000:
                        raise Exception("Generated audio file is too small, may be corrupted")

                    self.log(f"✓ TTS conversion successful with API key #{i}: {audio_size / 1024:.1f} KB")

                    # Return the path and speed factor from match_tempo
                    return self.match_tempo(temp_audio, reference_audio)

                else:
                    error_detail = response.text[:200] if len(response.text) > 200 else response.text
                    raise Exception(f"TTS API error ({response.status_code}): {error_detail}")

            except Exception as e:
                last_error = e
                error_text = str(e).lower()
                self.log(f"✗ TTS API key #{i} failed: {str(e)}")

                if any(keyword in error_text for keyword in ["rate limit", "quota", "limit exceeded", "429"]):
                    self.log(f"Rate limit detected for TTS API key #{i}, setting cooldown...")
                    self.set_key_cooldown('elevenlabs', api_key)
                elif any(keyword in error_text for keyword in ["unauthorized", "invalid", "403", "401"]):
                    self.log(f"Authentication error for TTS API key #{i}")
                elif "timeout" in error_text:
                    self.log(f"Timeout error for TTS API key #{i}")
                elif "voice" in error_text and "not found" in error_text:
                    self.log(f"Invalid voice ID for TTS API key #{i}")

                continue

        error_msg = f"All {len(available_keys)} available ElevenLabs TTS API keys failed."
        if last_error:
            error_msg += f" Last error: {str(last_error)}"
        raise ConnectionError(error_msg)

    def get_audio_duration(self, file_path):
        """Modified version using dynamic FFmpeg path"""
        try:
            _, ffprobe_cmd = self.get_ffmpeg_command()
            result = subprocess.run([ffprobe_cmd, "-v", "error", "-show_entries",
                                     "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
                                     file_path],
                                    check=True, capture_output=True, text=True,
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            return float(result.stdout.strip())
        except (subprocess.CalledProcessError, ValueError, FileNotFoundError) as e:
            self.log(f"Error getting audio duration: {e}")
            return 0.0

    def gemini_text_to_speech(self, text_file, reference_audio):
        """Alternative TTS using Gemini API"""
        self.log("Starting Gemini Text-to-Speech conversion...")
        try:
            # Read text content
            with open(text_file, 'r', encoding='utf-8') as f:
                text_content = f.read().strip()
        except Exception as e:
            raise Exception(f"Failed to read text file: {str(e)}")

        if not text_content:
            raise ValueError("Input text file is empty")

        lang_code = self.get_language_preference(text_content)
        self.log(f"Gemini TTS: Generating speech for language '{lang_code}'.")

        self.log(f"Text length: {len(text_content)} characters")

        # Get available Gemini keys
        available_keys = self.get_available_keys('gemini')
        self.log(f"Found {len(available_keys)} available Gemini API keys for TTS")

        if not available_keys:
            raise ConnectionError("No available Gemini API keys for TTS.")

        last_error = None
        for i, key_info in enumerate(available_keys, 1):
            if not self.processing:
                return None, None

            api_key = key_info['key']

            try:
                self.log(f"Attempting Gemini TTS with API key #{i}/{len(available_keys)}...")

                # Create temp audio file
                temp_audio = self.get_temp_file(suffix=".wav")

                # Call Gemini TTS
                import google.generativeai as genai
                from google.generativeai import types
                import wave

                def wave_file(filename, pcm, channels=1, rate=24000, sample_width=2):
                    with wave.open(filename, "wb") as wf:
                        wf.setnchannels(channels)
                        wf.setsampwidth(sample_width)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)

                genai.configure(api_key=api_key)
                model = genai.GenerativeModel("gemini-2.5-flash-preview-tts")

                generation_config = {
                    "response_modalities": ["AUDIO"],
                    "speech_config": {
                        "voice_config": {
                            "prebuilt_voice_config": {
                                "voice_name": self.gemini_voice_name.get()
                            }
                        }
                    }
                }

                response = model.generate_content(
                    text_content,
                    generation_config=generation_config
                )

                # Extract and save audio
                audio_data = response.candidates[0].content.parts[0].inline_data.data
                wave_file(temp_audio, audio_data)

                audio_size = os.path.getsize(temp_audio)
                if audio_size < 1000:
                    raise Exception("Generated audio file is too small, may be corrupted")

                self.log(f"✓ Gemini TTS conversion successful with API key #{i}: {audio_size / 1024:.1f} KB")

                # Return the path and speed factor from match_tempo
                return self.match_tempo(temp_audio, reference_audio)

            except Exception as e:
                last_error = e
                error_text = str(e).lower()
                self.log(f"✗ Gemini TTS API key #{i} failed: {str(e)}")

                if any(keyword in error_text for keyword in ["rate limit", "quota", "limit exceeded", "429"]):
                    self.log(f"Rate limit detected for Gemini TTS API key #{i}, setting cooldown...")
                    self.set_key_cooldown('gemini', api_key)
                elif any(keyword in error_text for keyword in ["unauthorized", "invalid", "403", "401"]):
                    self.log(f"Authentication error for Gemini TTS API key #{i}")
                elif "timeout" in error_text:
                    self.log(f"Timeout error for Gemini TTS API key #{i}")

                continue

        error_msg = f"All {len(available_keys)} available Gemini API keys failed for TTS."
        if last_error:
            error_msg += f" Last error: {str(last_error)}"
        raise ConnectionError(error_msg)

    def text_to_speech(self, text_file, reference_audio):
        """Convert text to speech using selected TTS provider"""
        provider = self.tts_provider.get()
        self.log(f"Using TTS provider: {provider}")

        if provider == "gemini":
            return self.gemini_text_to_speech(text_file, reference_audio)
        else:
            return self.elevenlabs_text_to_speech(text_file, reference_audio)

    def log_word_count_summary(self, original, rephrased):
        diff = rephrased - original
        percent = (diff / original * 100) if original > 0 else 0
        self.log(f"Word count summary: {original} -> {rephrased} words ({diff:+} words, {percent:+.1f}%)")

    def detect_language_simple(self, text):
        if not text or len(text.strip()) < 10:
            return "unknown"

        text_lower = text.lower()

        lang_words = {
            "id": [
                'dan', 'yang', 'dengan', 'untuk', 'dari', 'adalah', 'ini', 'itu',
                'tidak', 'akan', 'ada', 'atau', 'juga', 'pada', 'dapat', 'dalam',
                'ke', 'di', 'kita', 'saya', 'kami', 'mereka', 'dia', 'sudah',
                'belum', 'masih', 'jadi', 'bisa', 'harus', 'kalau', 'karena',
                'tetapi', 'namun', 'sehingga', 'kemudian', 'sekarang', 'nanti'
            ],
            "en": [
                'the', 'and', 'that', 'with', 'for', 'are', 'this', 'not',
                'will', 'have', 'can', 'they', 'you', 'was', 'from', 'but',
                'all', 'any', 'your', 'how', 'said', 'each', 'which', 'she',
                'do', 'has', 'its', 'would', 'make', 'like', 'into', 'him',
                'time', 'two', 'more', 'very', 'what', 'know', 'just', 'first'
            ],
            "es": [
                'de', 'la', 'que', 'el', 'en', 'y', 'a', 'los', 'se', 'del', 'las',
                'un', 'por', 'con', 'no', 'una', 'su', 'para', 'es', 'al', 'lo',
                'como', 'más', 'pero', 'sus', 'le', 'ya', 'o', 'este', 'ha', 'sí'
            ],
            "pt": [
                'de', 'a', 'o', 'que', 'e', 'do', 'da', 'em', 'um', 'para', 'com',
                'não', 'uma', 'os', 'no', 'se', 'na', 'por', 'mais', 'as', 'dos',
                'como', 'mas', 'foi', 'ao', 'ele', 'das', 'tem', 'à', 'seu', 'sua'
            ],
            "ch": [
                '的', '一', '是', '不', '了', '在', '人', '有', '我', '他', '这', '个', '们',
                '中', '来', '上', '大', '为', '和', '国', '子', '说', '也', '时', '年',
                '得', '道', '就', '那', '要', '下', '以', '生', '会', '自', '着', '去',
                '之', '过'
            ]
        }

        words_in_text = text_lower.split()
        total_words = len(words_in_text)
        if total_words == 0:
            return "unknown"

        counts = {lang: 0 for lang in lang_words.keys()}

        for word in words_in_text:
            clean_word = word.strip('.,!?;:"()[]{}')
            for lang, word_list in lang_words.items():
                if clean_word in word_list:
                    counts[lang] += 1
                    break

        confidences = {lang: (count / total_words) * 100 for lang, count in counts.items()}

        log_msg = "Language detection - " + ", ".join([f"{lang.upper()}: {counts[lang]}/{total_words} ({conf:.1f}%)" for lang, conf in confidences.items()])
        self.log(log_msg)

        # Find the language with the highest count, but only if its confidence is above a threshold
        best_lang = "unknown"
        max_count = 0
        for lang, count in counts.items():
            if count > max_count and confidences[lang] >= 4:
                max_count = count
                best_lang = lang

        if best_lang != "unknown":
            return best_lang
        else:
            return self.detect_language_fallback(text_lower)

    def detect_language_fallback(self, text_lower):
        id_patterns = ['ng ', 'ny ', 'kan ', 'lah ', 'kah ', 'an ', 'er ', 'in ']
        en_patterns = ['ing ', 'ion ', 'ed ', 'er ', 'ly ', 'th ', 'ch ']

        id_pattern_count = sum(1 for pattern in id_patterns if pattern in text_lower)
        en_pattern_count = sum(1 for pattern in en_patterns if pattern in text_lower)

        if id_pattern_count > en_pattern_count:
            self.log("Fallback detection: Indonesian (pattern-based)")
            return "id"
        elif en_pattern_count > id_pattern_count:
            self.log("Fallback detection: English (pattern-based)")
            return "en"
        else:
            self.log("Fallback detection: Unknown language")
            return "unknown"

    def rephrase_with_gemini(self, model, text, target_count):
        min_acceptable = int(target_count * 0.85)
        max_acceptable = int(target_count * 1.0)

        # Gunakan preferensi bahasa dari user atau deteksi otomatis
        detected_lang = self.get_language_preference(text)

        self.log(f"Using language: {detected_lang} (preference: {self.language_preference.get()})")

        if detected_lang == "id":
            instruction = f"""SYARAT WAJIB:
- Kalimat pertama jadikan HOOK yang punchy sesuai konteks kalimat "{text}" Asli
- Gunakan kata-kata yang berbeda tapi makna sama
- Struktur kalimat harus berbeda dari aslinya
- Pertahankan SEMUA informasi penting
- HARUS menghasilkan {min_acceptable}-{max_acceptable} kata (target ideal: {target_count} kata)
- Tidak menjelaskan atau menambah keterangan
- Tidak menambah karakter jika tidak ada
- Persingkat dengan menggabungkan kalimat jika terlalu panjang
- WAJIB menggunakan bahasa Indonesia SAJA

Teks asli ({len(text.split())} kata): "{text}"

Versi yang ditulis ulang ({target_count} kata):"""

        elif detected_lang == "en":
            instruction = f"""MANDATORY REQUIREMENTS:
- The first sentence makes a punchy HOOK according to the context of the original "{text}" sentence
- Use different words but same meaning
- Sentence structure must differ from original
- Preserve ALL important information
- MUST produce {min_acceptable}-{max_acceptable} words (ideal target: {target_count} words)
- No explanation or additional information. No additional characters if there aren't any.
- Shorten by combining sentences if too long
- MUST use English language ONLY

Original text ({len(text.split())} words): "{text}"

Rewritten version ({target_count} words):"""

        elif detected_lang == "es":
            instruction = f"""REQUISITOS OBLIGATORIOS:
- La primera frase debe ser un GANCHO impactante y relevante al contexto de la oración original "{text}".
- Usa palabras diferentes pero con el mismo significado.
- La estructura de la oración debe ser diferente a la original.
- Conserva TODA la información importante.
- DEBE producir entre {min_acceptable} y {max_acceptable} palabras (objetivo ideal: {target_count} palabras).
- Sin explicaciones ni información adicional. No añadas caracteres si no existen.
- Acorta combinando oraciones si es demasiado largo.
- DEBE usar solo el idioma español.

Texto original ({len(text.split())} palabras): "{text}"

Versión reescrita ({target_count} palabras):"""

        elif detected_lang == "pt":
            instruction = f"""REQUISITOS OBRIGATÓRIOS:
- A primeira frase deve ser um GANCHO impactante e relevante ao contexto da oração original "{text}".
- Use palavras diferentes, mas com o mesmo significado.
- A estrutura da frase deve ser diferente da original.
- Preserve TODA a informação importante.
- DEVE produzir entre {min_acceptable} e {max_acceptable} palavras (meta ideal: {target_count} palavras).
- Sem explicações ou informações adicionais. Não adicione caracteres se não existirem.
- Encurte combinando frases se for muito longo.
- DEVE usar apenas o idioma português.

Texto original ({len(text.split())} palavras): "{text}"

Versão reescrita ({target_count} palavras):"""

        elif detected_lang == "ch":
            instruction = f"""强制性要求:
- 第一句话根据原文“{text}”的上下文，做一个有力的HOOK
- 使用不同的词语，但意思相同
- 句子结构必须与原文不同
- 保留所有重要信息
- 必须产生 {min_acceptable}-{max_acceptable} 个词（理想目标：{target_count} 个词）
- 没有解释或附加信息。如果原文没有，不要添加额外的字符。
- 如果太长，通过合并句子来缩短
- 只能使用中文

原文 ({len(text.split())} 词): "{text}"

重写版本 ({target_count} 词):"""

        else:  # unknown atau fallback
            instruction = f"""MANDATORY REQUIREMENTS:
- The first sentence makes a punchy HOOK according to the context of the original "{text}" sentence
- Use different words but same meaning
- Sentence structure must differ from original
- Preserve ALL important information
- MUST produce {min_acceptable}-{max_acceptable} words (ideal target: {target_count} words)
- No explanation or additional information. No additional characters if there aren't any.
- Shorten by combining sentences if too long

Original text ({len(text.split())} words): "{text}"

Rewritten version ({target_count} words):"""

        try:
            response = model.generate_content(instruction)
            rephrased = self.clean_text(response.text)

            if detected_lang != "unknown":
                output_lang = self.detect_language_simple(rephrased)
                if output_lang != "unknown" and detected_lang != output_lang:
                    self.log(f"WARNING: Language mismatch! Input: {detected_lang}, Output: {output_lang}. Retrying with stricter prompt...")

                    strict_prompt = ""
                    if detected_lang == "id":
                        strict_prompt = f"""SYARAT WAJIB - BAHASA INDONESIA:
- Kalimat pertama jadikan HOOK yang punchy sesuai konteks kalimat "{text}" Asli
- Gunakan kata berbeda tapi makna sama
- Struktur kalimat berbeda dari asli
- Pertahankan SEMUA informasi penting
- HARUS {min_acceptable}-{max_acceptable} kata
- Tidak menjelaskan atau tambah keterangan
- Tidak menambah karakter jika tidak ada.
- Persingkat gabungkan kalimat jika panjang
- WAJIB bahasa Indonesia saja

Teks: "{text}" -> Tulis ulang ({target_count} kata):"""
                    elif detected_lang == "es":
                        strict_prompt = f"""REQUISITOS OBLIGATORIOS - ESPAÑOL SOLAMENTE:
- La primera frase debe ser un GANCHO impactante, relevante al contexto de "{text}".
- Palabras diferentes, mismo significado.
- Estructura de oración diferente a la original.
- Conservar TODA la información importante.
- DEBE tener entre {min_acceptable}-{max_acceptable} palabras.
- Sin explicaciones ni añadidos.
- No añadir caracteres si no existen.
- Acortar combinando frases si es necesario.
- Solo en idioma español.

Texto: "{text}" -> Reescribir ({target_count} palabras):"""
                    elif detected_lang == "pt":
                        strict_prompt = f"""REQUISITOS OBLIGATÓRIOS - SOMENTE PORTUGUÊS:
- A primeira frase deve ser um GANCHO impactante, relevante al contexto de "{text}".
- Palavras diferentes, mesmo significado.
- Estrutura da frase diferente da original.
- Preservar TODA a informação importante.
- DEVE ter entre {min_acceptable}-{max_acceptable} palavras.
- Sem explicações ou acréscimos.
- Não adicionar caracteres se não existirem.
- Encurtar combinando frases se necessário.
- Apenas em idioma português.

Texto: "{text}" -> Reescrever ({target_count} palabras):"""
                    else:  # Fallback to English
                        strict_prompt = f"""MANDATORY - ENGLISH ONLY:
- The first sentence makes a punchy HOOK according to the context of the original "{text}" sentence
- Different words, same meaning
- Different sentence structure
- Preserve ALL information
- MUST be {min_acceptable}-{max_acceptable} words
- No explanation or additions
- No additional characters if there aren't any.
- Combine sentences if too long
- English language only

Text: "{text}" -> Rewrite ({target_count} words):"""

                    if strict_prompt:
                        try:
                            response = model.generate_content(strict_prompt)
                            rephrased = self.clean_text(response.text)
                        except Exception as retry_error:
                            self.log(f"Retry failed: {retry_error}, using first attempt")

            word_count = len(rephrased.split())
            deviation = abs(word_count - target_count) / target_count * 100 if target_count > 0 else 0
            self.log(f"    Attempt: {target_count} -> {word_count} words (deviation: {deviation:.1f}%)")

            return rephrased

        except Exception as e:
            self.log(f"    Gemini error: {e}. Fallback to original text.")
            raise e

    def clean_text(self, text):
        cleaned = re.sub(r'[\*`"]', '', text)
        cleaned = re.sub(r'\s+', ' ', cleaned)
        cleaned = cleaned.strip()

        artifacts = [
            "Here is the rewritten text:",
            "Here's the rewritten text:",
            "Berikut adalah teks yang ditulis ulang:",
            "Teks yang ditulis ulang:",
            "Rewritten text:",
            "**",
            "*"
        ]

        for artifact in artifacts:
            cleaned = cleaned.replace(artifact, "")

        return cleaned.strip()

    def match_tempo(self, input_audio, reference_audio):
        """Modified version using dynamic FFmpeg path"""
        self.log("Starting tempo matching...")
        ref_duration = self.get_audio_duration(reference_audio)
        gen_duration = self.get_audio_duration(input_audio)
        self.log(f"Reference: {ref_duration:.2f}s | Generated: {gen_duration:.2f}s")

        ffmpeg_cmd, _ = self.get_ffmpeg_command()
        working_audio, working_duration = input_audio, gen_duration

        if self.enable_silence_removal.get():
            self.log("Removing silence from generated audio...")
            temp_audio_no_silence = self.get_temp_file(suffix=".mp3")
            try:
                threshold_db = float(self.silence_threshold.get())
            except ValueError:
                threshold_db = -40
            try:
                cmd = [ffmpeg_cmd, "-y", "-i", input_audio, "-af",
                       f"silenceremove=stop_periods=-1:stop_duration=0.3:stop_threshold={threshold_db}dB",
                       temp_audio_no_silence]

                subprocess.run(cmd, check=True, capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)

                working_audio = temp_audio_no_silence
                working_duration = self.get_audio_duration(working_audio)
                self.log(f"Duration after silence removal: {working_duration:.2f}s")
            except subprocess.CalledProcessError as e:
                self.log(f"Error removing silence: {e.stderr.decode()}")

        base_name = os.path.splitext(os.path.basename(reference_audio))[0]
        sanitized_base_name = re.sub(r'[\\/*?:"<>|]', '_', base_name)
        final_path = self.get_output_path(f"{sanitized_base_name}_processed.mp3")

        speed_factor = 1.0
        if not ref_duration or not working_duration or abs(ref_duration - working_duration) < 2.0:
            self.log("Durations are similar, skipping tempo adjustment.")
            shutil.move(working_audio, final_path)
            return final_path, speed_factor

        speed_factor = min(2.0, max(0.5, working_duration / ref_duration))
        self.log(f"Applying speed adjustment factor: {speed_factor:.4f}")

        cmd = [ffmpeg_cmd, "-y", "-i", working_audio, "-filter:a",
               f"atempo={speed_factor}", "-b:a", "192k", final_path]

        subprocess.run(cmd, check=True, capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)

        final_duration = self.get_audio_duration(final_path)
        self.log(f"Final duration: {final_duration:.2f}s (Target: {ref_duration:.2f}s)")
        self.log(f"✓ Tempo-matched audio saved as: {final_path}")
        return final_path, speed_factor

    def convert_to_flac(self, input_path, output_path):
        """Modified version using dynamic FFmpeg path"""
        ffmpeg_cmd, _ = self.get_ffmpeg_command()
        cmd = [ffmpeg_cmd, "-y", "-i", input_path, "-ac", "1", "-ar", "16000", output_path]
        subprocess.run(cmd, check=True, capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)

    def format_srt_time(self, seconds):
        h, rem = divmod(seconds, 3600)
        m, s = divmod(rem, 60)
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s - int(s)) * 1000):03d}"

    def create_srt_file_safe(self, words, full_text, duration, output_file):
        with open(output_file, 'w', encoding='utf-8') as f:
            if not words or not isinstance(words, list) or len(words) == 0:
                self.log("No word timing data available, creating simple SRT")
                f.write(f"1\n00:00:00,000 --> {self.format_srt_time(duration)}\n{full_text}\n\n")
                return

            first_word = words[0]
            if not isinstance(first_word, dict) or 'word' not in first_word:
                self.log("Invalid word data structure, creating simple SRT")
                f.write(f"1\n00:00:00,000 --> {self.format_srt_time(duration)}\n{full_text}\n\n")
                return

            try:
                segments = []
                current_words = []
                start_time = words[0]['start']

                for i, word in enumerate(words):
                    if 'word' not in word or 'start' not in word or 'end' not in word:
                        continue

                    current_words.append(word['word'])
                    is_last = (i == len(words) - 1)
                    pause = not is_last and i + 1 < len(words) and (words[i+1]['start'] - word['end'] > 0.7)

                    if is_last or pause:
                        segments.append({
                            'start': start_time,
                            'end': word['end'],
                            'text': " ".join(current_words)
                        })
                        if not is_last and i + 1 < len(words):
                            current_words = []
                            start_time = words[i+1]['start']

                for i, seg in enumerate(segments, 1):
                    f.write(f"{i}\n{self.format_srt_time(seg['start'])} --> {self.format_srt_time(seg['end'])}\n{seg['text']}\n\n")

                self.log(f"Created SRT with {len(segments)} segments from {len(words)} words")

            except Exception as e:
                self.log(f"Error processing word timing data: {e}, creating simple SRT")
                f.seek(0)
                f.truncate()
                f.write(f"1\n00:00:00,000 --> {self.format_srt_time(duration)}\n{full_text}\n\n")

    def create_srt_from_characters(self, characters_data, full_text, duration, output_file):
        if not characters_data or not isinstance(characters_data, list):
            self.log("No valid character alignment data, creating simple SRT")
            self.create_simple_srt_file(full_text, duration, output_file)
            return

        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                words = []
                current_word = ""
                current_start = None
                current_end = None

                for char_data in characters_data:
                    if not isinstance(char_data, dict) or 'character' not in char_data:
                        continue

                    char = char_data['character']
                    char_start = char_data.get('start_time_seconds', 0)
                    char_end = char_data.get('end_time_seconds', char_start)

                    if char == ' ':
                        if current_word and current_start is not None:
                            words.append({
                                'word': current_word,
                                'start': current_start,
                                'end': current_end
                            })
                        current_word = ""
                        current_start = None
                        current_end = None
                    else:
                        if current_start is None:
                            current_start = char_start
                        current_end = char_end
                        current_word += char

                if current_word and current_start is not None:
                    words.append({
                        'word': current_word,
                        'start': current_start,
                        'end': current_end
                    })

                if not words:
                    f.write(f"1\n00:00:00,000 --> {self.format_srt_time(duration)}\n{full_text}\n\n")
                    return

                self.create_srt_from_words_list(words, f, duration)

        except Exception as e:
            self.log(f"Error creating SRT from characters: {e}, using simple format")
            self.create_simple_srt_file(full_text, duration, output_file)

    def create_srt_from_words_list(self, words, file_handle, duration):
        segments = []
        current_words = []
        start_time = words[0]['start']

        for i, word in enumerate(words):
            current_words.append(word['word'])
            is_last = (i == len(words) - 1)
            pause = not is_last and (words[i+1]['start'] - word['end'] > 0.7)

            if is_last or pause:
                segments.append({
                    'start': start_time,
                    'end': word['end'],
                    'text': " ".join(current_words)
                })
                if not is_last:
                    current_words = []
                    start_time = words[i+1]['start']

        for i, seg in enumerate(segments, 1):
            file_handle.write(f"{i}\n{self.format_srt_time(seg['start'])} --> {self.format_srt_time(seg['end'])}\n{seg['text']}\n\n")

        self.log(f"Created SRT with {len(segments)} segments from {len(words)} words")

    def create_simple_srt_file(self, text, duration, output_file):
        with open(output_file, 'w', encoding='utf-8') as f:
            words = text.split()
            max_words_per_segment = 15

            if len(words) <= max_words_per_segment:
                f.write(f"1\n00:00:00,000 --> {self.format_srt_time(duration)}\n{text}\n\n")
            else:
                segments = []
                for i in range(0, len(words), max_words_per_segment):
                    segment_words = words[i:i + max_words_per_segment]
                    segments.append(" ".join(segment_words))

                segment_duration = duration / len(segments)
                for i, segment_text in enumerate(segments):
                    start_time = i * segment_duration
                    end_time = (i + 1) * segment_duration
                    if i == len(segments) - 1:
                        end_time = duration

                    f.write(f"{i + 1}\n")
                    f.write(f"{self.format_srt_time(start_time)} --> {self.format_srt_time(end_time)}\n")
                    f.write(f"{segment_text}\n\n")

        self.log(f"Created simple SRT with {len(segments) if len(words) > max_words_per_segment else 1} segments")

    # --- Post-VO Auto-Caption helpers (words -> ASS karaoke) ---
    def generate_ass_from_words(self, words, out_ass_path, fontname="Montserrat", fontsize=56,
                                playres_x=1080, playres_y=1920, max_chars_per_line=36,
                                gap_newline_sec=0.45, min_cs=1):
        """Generate ASS karaoke subtitles from ElevenLabs 'words' list.

        words: list of { 'word': str, 'start': float, 'end': float }
        Writes an .ass file with Karaoke style and {\\kNN} per word.
        """
        if not words or not isinstance(words, list):
            raise ValueError("Invalid words list for ASS generation")

        # Header and style
        header = [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {int(playres_x)}",
            f"PlayResY: {int(playres_y)}",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
            f"Style: Karaoke,{fontname},{int(fontsize)},&H00FFFFFF,&H00AAAAAA,&H96000000,&H64000000,0,0,0,0,100,100,0,0,1,3,0,2,50,50,120,1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]

        # Group words into lines based on pause and max chars
        def fmt_time(t):
            # ASS uses h:MM:SS.cs (centiseconds)
            h = int(t // 3600)
            m = int((t % 3600) // 60)
            s = int(t % 60)
            cs = int(round((t - int(t)) * 100))
            return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"

        events = []
        current = []
        current_chars = 0
        line_start = None

        def flush_line():
            nonlocal current, current_chars, line_start
            if not current:
                return
            start = current[0]['start']
            end = current[-1]['end']
            # Build karaoke tags
            parts = []
            for w in current:
                dur_cs = max(min_cs, int(round((float(w['end']) - float(w['start'])) * 100)))
                text = str(w['word'])
                parts.append(f"{{\\k{dur_cs}}}{text}")
            text_k = " ".join(parts)
            events.append(f"Dialogue: 0,{fmt_time(start)},{fmt_time(end)},Karaoke,,0,0,0,,{text_k}")
            current = []
            current_chars = 0
            line_start = None

        def _get_time(d, key_candidates_sec, key_candidates_ms):
            for k in key_candidates_sec:
                if k in d and d[k] is not None:
                    try:
                        return float(d[k])
                    except Exception:
                        pass
            for k in key_candidates_ms:
                if k in d and d[k] is not None:
                    try:
                        return float(d[k]) / 1000.0
                    except Exception:
                        pass
            return None

        for i, w in enumerate(words):
            if not isinstance(w, dict):
                continue
            word_text = (str(w.get('word') or w.get('text') or w.get('token') or "")).strip()
            if word_text == "":
                continue
            start = _get_time(w, ['start', 'start_time', 'start_seconds', 'start_time_seconds'], ['start_ms'])
            end = _get_time(w, ['end', 'end_time', 'end_seconds', 'end_time_seconds'], ['end_ms'])
            if start is None or end is None:
                continue
            if line_start is None:
                line_start = start
            # Pause-based flush
            if current:
                prev_end = float(current[-1]['end'])
                if (start - prev_end) >= float(gap_newline_sec):
                    flush_line()
                    line_start = start
            # Char limit flush
            projected = current_chars + (1 if current_chars > 0 else 0) + len(word_text)
            if projected > int(max_chars_per_line) and current:
                flush_line()
                line_start = start
            current.append({'word': word_text, 'start': start, 'end': end})
            current_chars = (current_chars + (1 if current_chars > 0 else 0) + len(word_text))

        flush_line()

        with open(out_ass_path, 'w', encoding='utf-8') as f:
            f.write("\n".join(header + events) + "\n")

    def speech_to_text_get_words(self, audio_file):
        """Run ElevenLabs STT requesting word-level output and return JSON."""
        duration = self.get_audio_duration(audio_file)
        # No limits - process any duration
        temp_flac = self.get_temp_file(suffix=".flac")
        self.convert_to_flac(audio_file, temp_flac)
        available_keys = self.get_available_keys('elevenlabs')
        if not available_keys:
            raise ConnectionError("No available ElevenLabs STT API keys. All keys may be in cooldown.")
        last_error = None
        for i, key_info in enumerate(available_keys, 1):
            api_key = key_info['key']
            try:
                self.log(f"Attempting STT (word-level) with key #{i}...")
                result = self.elevenlabs_stt(temp_flac, api_key, request_words=True)
                if not result:
                    raise Exception("Empty STT result")
                # Normalize words structure (various key shapes)
                words_raw = result.get('words') or result.get('alignment', {}).get('words') or []
                words = []
                for w in words_raw if isinstance(words_raw, list) else []:
                    if not isinstance(w, dict):
                        continue
                    word_text = (w.get('word') or w.get('text') or w.get('token') or "").strip()
                    # Map times (seconds or ms)
                    def _get_time(d, key_candidates_sec, key_candidates_ms):
                        for k in key_candidates_sec:
                            if k in d and d[k] is not None:
                                try:
                                    return float(d[k])
                                except Exception:
                                    pass
                        for k in key_candidates_ms:
                            if k in d and d[k] is not None:
                                try:
                                    return float(d[k]) / 1000.0
                                except Exception:
                                    pass
                        return None
                    start = _get_time(w, ['start', 'start_time', 'start_seconds', 'start_time_seconds'], ['start_ms'])
                    end = _get_time(w, ['end', 'end_time', 'end_seconds', 'end_time_seconds'], ['end_ms'])
                    if word_text and start is not None and end is not None:
                        words.append({'word': word_text, 'start': start, 'end': end})

                if words:
                    self.log(f"Post-VO STT: normalized {len(words)} words")
                    # Return normalized format while preserving text
                    return {'words': words, 'text': result.get('text', '')}
                else:
                    # If words missing, but characters available, try to build words from characters
                    chars = result.get('alignment', {}).get('characters') or []
                    if isinstance(chars, list) and chars:
                        try:
                            tmp_srt = self.get_temp_file(suffix='.srt')
                            self.create_srt_from_characters(chars, result.get('text', ''), duration, tmp_srt)
                            # Parse the SRT back into word-like chunks by splitting text
                            # Fallback: single event words with approximate equal durations
                            # For simplicity, return empty to trigger error downstream
                        except Exception:
                            pass
                    raise Exception("No usable word-level timestamps in STT result")
            except Exception as e:
                last_error = e
                self.log(f"STT word-level failed with key #{i}: {e}")
                continue
        if last_error:
            raise last_error
        raise Exception("STT failed for all keys")

    def parse_srt(self, file_path):
        with open(file_path, 'r', encoding='utf-8') as f: content = f.read()
        pattern = r"(\d+)\s+(\d{2}:\d{2}:\d{2},\d{3})\s+-->\s+(\d{2}:\d{2}:\d{2},\d{3})\s+([\s\S]*?)(?=\n\d+\n|\Z)"
        return [{"id": int(m[0]), "start": m[1], "end": m[2], "text": m[3].replace('\n', ' ').strip()} for m in re.findall(pattern, content)]

def main():
    """Main application entry point dengan proper window management"""
    # Create ttkbootstrap Window with darkly theme
    root = Window(themename="darkly")

    app = AudioPipelineGUI(root)

    def on_closing():
        """Handle application closing dengan cleanup yang proper"""
        if app.processing:
            if messagebox.askyesno("Confirm Exit", "Processing is currently running. Stop and exit?"):
                app.stop_processing()
            else:
                return

        if app.extracting:
            if messagebox.askyesno("Confirm Exit", "Audio extraction is running. Stop and exit?"):
                app.stop_audio_extraction()
            else:
                return

        if app.generating_titles:
            if messagebox.askyesno("Confirm Exit", "Title generation is running. Stop and exit?"):
                app.stop_title_generation()
            else:
                return

        app.cleanup_temp_dir()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_closing)

    root.update_idletasks()
    width = 600
    height = 800
    x = (root.winfo_screenwidth() // 2) - (width // 2)
    y = (root.winfo_screenheight() // 2) - (height // 2)
    root.geometry(f'{width}x{height}+{x}+{y}')

    root.mainloop()

if __name__ == "__main__":
    main()
