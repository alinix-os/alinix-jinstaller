# ==============================================================================
#              Alinix — JInstaller (Plugin do Ubiquity)
# ==============================================================================
# Implementação do passo de personalização do Alinix OS como um plugin oficial do Ubiquity.
# Desenvolvido em Python 3 + GTK 3.
# ==============================================================================

import os
import re
import json
import subprocess
from pathlib import Path

import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, Gdk, GLib

from ubiquity import plugin

class PageGtk(plugin.PluginUI):
    plugin_title = 'alinix/text/title'

    def __init__(self, controller, *args, **kwargs):
        self.controller = controller
        self.is_vm, self.vm_type = self.detect_virtualization()
        
        # Estado interno
        self.selected_profile = "default"
        self.selected_theme = "escuro"
        self.selected_accent = "blue"
        self.install_jwin = True
        self.install_jandroid = True
        self.jandroid_ram = "4G"
        self.selected_browser = "firefox"
        self.dev_tools = {
            "docker": False,
            "node": False,
            "rust": False,
            "go": False,
            "dotnet": False,
            "vscode": False
        }
        # Pacotes de jogos ativados pelo perfil Gamer (installer.md → Gamer)
        self.gaming = {
            "steam": False,
            "mangohud": False,
            "gamemode": False,
            "vulkan": False
        }
        self.cpu_vendor = self.detect_cpu_vendor()
        self.drivers = {
            "proprietary": True,
            "firmware": True,
            "codecs": True,
            "microcode_intel": self.cpu_vendor == "intel",
            "microcode_amd": self.cpu_vendor == "amd",
            "guest_additions": self.is_vm
        }

        self._suppress_dev_all = False
        self.build_ui()
        self.apply_profile_selections()

    def build_ui(self):
        # Container Principal Gtk3
        self.page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.page.set_border_width(18)

        # ScrolledWindow para rolar as opções
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.page.pack_start(scrolled, True, True, 0)

        box_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        scrolled.add(box_content)

        # 1. Escolha do Perfil
        lbl_profile = Gtk.Label()
        lbl_profile.set_markup("<b>1. Selecione seu Perfil de Instalação</b>")
        lbl_profile.set_xalign(0.0)
        box_content.pack_start(lbl_profile, False, False, 0)

        self.combo_profile = Gtk.ComboBoxText()
        self.combo_profile.append("default", "Padrão (Firefox + JAndroid + Drivers)")
        self.combo_profile.append("developer", "Desenvolvedor (Docker, Node, Rust, VS Code)")
        self.combo_profile.append("gamer", "Gamer (Steam, JWin, drivers Vulkan, MangoHud)")
        self.combo_profile.append("minimum", "Mínimo (Sem pacotes adicionais)")
        self.combo_profile.append("custom", "Personalizado (Escolha manual)")
        self.combo_profile.set_active(0)
        self.combo_profile.connect("changed", self.on_profile_changed)
        box_content.pack_start(self.combo_profile, False, False, 0)

        # 2. Subsistemas e Navegadores
        lbl_compat = Gtk.Label()
        lbl_compat.set_markup("<b>2. Componentes e Subsistemas</b>")
        lbl_compat.set_xalign(0.0)
        box_content.pack_start(lbl_compat, False, False, 0)

        box_compat = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box_content.pack_start(box_compat, False, False, 0)

        # JWin Switch
        box_jwin = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        lbl_jwin = Gtk.Label(label="Instalar suporte a apps Windows (JWin)")
        box_jwin.pack_start(lbl_jwin, False, False, 0)
        self.switch_jwin = Gtk.Switch()
        self.switch_jwin.connect("notify::active", self.on_jwin_toggle)
        box_jwin.pack_end(self.switch_jwin, False, False, 0)
        box_compat.pack_start(box_jwin, False, False, 0)

        # JAndroid Switch
        box_jandroid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        lbl_jandroid = Gtk.Label(label="Instalar suporte a apps Android (JAndroid)")
        box_jandroid.pack_start(lbl_jandroid, False, False, 0)
        self.switch_jandroid = Gtk.Switch()
        self.switch_jandroid.connect("notify::active", self.on_jandroid_toggle)
        box_jandroid.pack_end(self.switch_jandroid, False, False, 0)
        box_compat.pack_start(box_jandroid, False, False, 0)

        # JAndroid RAM Limit selection
        self.box_ram = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        lbl_ram = Gtk.Label(label="Limite de RAM para o JAndroid")
        self.box_ram.pack_start(lbl_ram, False, False, 0)
        self.combo_ram = Gtk.ComboBoxText()
        self.combo_ram.append("unlimited", "Sem Limite")
        self.combo_ram.append("2G", "2 GB")
        self.combo_ram.append("4G", "4 GB")
        self.combo_ram.append("8G", "8 GB")
        self.combo_ram.set_active(2)
        self.combo_ram.connect("changed", self.on_ram_changed)
        self.box_ram.pack_end(self.combo_ram, False, False, 0)
        box_compat.pack_start(self.box_ram, False, False, 0)

        # Navegador de Internet
        box_browser = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        lbl_browser = Gtk.Label(label="Navegador Padrão:")
        box_browser.pack_start(lbl_browser, False, False, 0)
        
        self.radio_firefox = Gtk.RadioButton.new_with_label(None, "Firefox")
        self.radio_firefox.connect("toggled", self.on_browser_changed, "firefox")
        box_browser.pack_start(self.radio_firefox, False, False, 0)
        
        self.radio_chromium = Gtk.RadioButton.new_with_label_from_widget(self.radio_firefox, "Chromium")
        self.radio_chromium.connect("toggled", self.on_browser_changed, "chromium")
        box_browser.pack_start(self.radio_chromium, False, False, 0)
        box_compat.pack_start(box_browser, False, False, 0)

        # 3. Ferramentas Dev (Visualizado sob demanda)
        self.box_dev = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        lbl_dev = Gtk.Label()
        lbl_dev.set_markup("<b>3. Ferramentas de Desenvolvimento</b>")
        lbl_dev.set_xalign(0.0)
        self.box_dev.pack_start(lbl_dev, False, False, 0)

        # "Instalar tudo": marca/desmarca todas as ferramentas de uma vez
        self.chk_dev_all = Gtk.CheckButton(label="Instalar tudo")
        self.chk_dev_all.connect("toggled", self.on_dev_all_toggled)
        self.box_dev.pack_start(self.chk_dev_all, False, False, 0)

        dev_tools_meta = [
            ("docker", "Instalar Docker Desktop & Compose"),
            ("node", "Instalar Node.js (NVM) & npm"),
            ("rust", "Instalar Compilador Rust (Cargo)"),
            ("go", "Instalar Compilador Go"),
            ("dotnet", "Instalar .NET SDK (C#)"),
            ("vscode", "Instalar Visual Studio Code")
        ]

        self.dev_switches = {}
        for key, text in dev_tools_meta:
            b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            lbl = Gtk.Label(label=text)
            b.pack_start(lbl, False, False, 0)
            sw = Gtk.Switch()
            sw.connect("notify::active", self.on_dev_toggle, key)
            b.pack_end(sw, False, False, 0)
            self.box_dev.pack_start(b, False, False, 0)
            self.dev_switches[key] = sw

        box_content.pack_start(self.box_dev, False, False, 0)

        # 4. Aparência (Tema e Accent)
        lbl_appearance = Gtk.Label()
        lbl_appearance.set_markup("<b>4. Aparência e Tema Visual</b>")
        lbl_appearance.set_xalign(0.0)
        box_content.pack_start(lbl_appearance, False, False, 0)

        box_app = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        box_content.pack_start(box_app, False, False, 0)

        # Tema
        box_theme = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl_t = Gtk.Label(label="Tema:")
        lbl_t.set_xalign(0.0)
        box_theme.pack_start(lbl_t, False, False, 0)
        self.combo_theme = Gtk.ComboBoxText()
        self.combo_theme.append("claro", "Alinix Claro")
        self.combo_theme.append("claro-blur", "Alinix Claro - blur")
        self.combo_theme.append("escuro", "Alinix Escuro")
        self.combo_theme.append("escuro-blur", "Alinix Escuro - blur")
        # Padrão conforme installer.md: Alinix Escuro
        self.combo_theme.set_active(2)
        self.combo_theme.connect("changed", self.on_theme_changed)
        box_theme.pack_start(self.combo_theme, False, False, 0)
        box_app.pack_start(box_theme, True, True, 0)

        # Accent
        box_accent = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl_a = Gtk.Label(label="Destaque (Accent):")
        lbl_a.set_xalign(0.0)
        box_accent.pack_start(lbl_a, False, False, 0)
        self.combo_accent = Gtk.ComboBoxText()
        self.combo_accent.append("blue", "Azul")
        self.combo_accent.append("purple", "Roxo")
        self.combo_accent.append("green", "Verde")
        self.combo_accent.append("orange", "Laranja")
        self.combo_accent.set_active(0)
        self.combo_accent.connect("changed", self.on_accent_changed)
        box_accent.pack_start(self.combo_accent, False, False, 0)
        box_app.pack_start(box_accent, True, True, 0)

        # 5. Drivers e VM
        lbl_drivers = Gtk.Label()
        lbl_drivers.set_markup("<b>5. Hardware e Drivers de Convidado</b>")
        lbl_drivers.set_xalign(0.0)
        box_content.pack_start(lbl_drivers, False, False, 0)

        box_d = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box_content.pack_start(box_d, False, False, 0)

        self.chk_prop = Gtk.CheckButton(label="Instalar drivers proprietários (quando disponíveis)")
        self.chk_prop.set_active(True)
        self.chk_prop.connect("toggled", self.on_driver_toggled, "proprietary")
        box_d.pack_start(self.chk_prop, False, False, 0)

        self.chk_firmware = Gtk.CheckButton(label="Instalar firmware adicional")
        self.chk_firmware.set_active(True)
        self.chk_firmware.connect("toggled", self.on_driver_toggled, "firmware")
        box_d.pack_start(self.chk_firmware, False, False, 0)

        self.chk_codecs = Gtk.CheckButton(label="Instalar codecs multimídia (MP4, MP3, AAC, H.264)")
        self.chk_codecs.set_active(True)
        self.chk_codecs.connect("toggled", self.on_driver_toggled, "codecs")
        box_d.pack_start(self.chk_codecs, False, False, 0)

        self.chk_ucode_intel = Gtk.CheckButton(label="Microcode Intel")
        self.chk_ucode_intel.set_active(self.drivers["microcode_intel"])
        self.chk_ucode_intel.connect("toggled", self.on_driver_toggled, "microcode_intel")
        box_d.pack_start(self.chk_ucode_intel, False, False, 0)

        self.chk_ucode_amd = Gtk.CheckButton(label="Microcode AMD")
        self.chk_ucode_amd.set_active(self.drivers["microcode_amd"])
        self.chk_ucode_amd.connect("toggled", self.on_driver_toggled, "microcode_amd")
        box_d.pack_start(self.chk_ucode_amd, False, False, 0)

        # VM Guest additions
        box_vm_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.chk_vm = Gtk.CheckButton(label="Instalar drivers de convidado de máquina virtual")
        self.chk_vm.set_active(self.is_vm)
        self.chk_vm.connect("toggled", self.on_driver_toggled, "guest_additions")
        box_vm_row.pack_start(self.chk_vm, False, False, 0)

        if self.is_vm:
            lbl_badge = Gtk.Label()
            lbl_badge.set_markup(f" <span foreground='#d97706'>[ VM {self.vm_type} DETECTADA ]</span>")
            box_vm_row.pack_start(lbl_badge, False, False, 0)
            self.chk_vm.set_sensitive(False) # Força instalação
            
        box_d.pack_start(box_vm_row, False, False, 0)

    # ==============================================================================
    # LÓGICA E EVENTOS
    # ==============================================================================
    def detect_virtualization(self):
        try:
            out = subprocess.check_output(["systemd-detect-virt"], text=True, stderr=subprocess.DEVNULL).strip()
            if out and out != "none":
                return True, out.upper()
        except Exception:
            pass
        return False, ""

    def detect_cpu_vendor(self):
        """Retorna 'intel', 'amd' ou '' com base no fabricante da CPU."""
        try:
            info = Path("/proc/cpuinfo").read_text()
            if "GenuineIntel" in info:
                return "intel"
            if "AuthenticAMD" in info:
                return "amd"
        except Exception:
            pass
        return ""

    def on_profile_changed(self, combo):
        self.selected_profile = combo.get_active_id()
        self.apply_profile_selections()

    def apply_profile_selections(self):
        p = self.selected_profile
        
        # Padrão
        if p == "default":
            self.install_jwin = False
            self.install_jandroid = True
            self.selected_browser = "firefox"
            self.dev_tools = {k: False for k in self.dev_tools}
            self.gaming = {k: False for k in self.gaming}
            self.drivers["proprietary"] = True
            self.drivers["codecs"] = True
            self.box_dev.set_visible(False)
        # Dev
        elif p == "developer":
            self.install_jwin = False
            self.install_jandroid = True
            self.selected_browser = "firefox"
            self.dev_tools = {k: True for k in self.dev_tools}
            self.gaming = {k: False for k in self.gaming}
            self.drivers["proprietary"] = True
            self.drivers["codecs"] = True
            self.box_dev.set_visible(True)
        # Gamer (Steam, MangoHud, GameMode, JWin, Drivers Vulkan)
        elif p == "gamer":
            self.install_jwin = True
            self.install_jandroid = False
            self.selected_browser = "firefox"
            self.dev_tools = {k: False for k in self.dev_tools}
            self.gaming = {k: True for k in self.gaming}
            self.drivers["proprietary"] = True
            self.drivers["codecs"] = True
            self.box_dev.set_visible(False)
        # Mínimo
        elif p == "minimum":
            self.install_jwin = False
            self.install_jandroid = False
            self.selected_browser = "firefox"
            self.dev_tools = {k: False for k in self.dev_tools}
            self.gaming = {k: False for k in self.gaming}
            self.drivers["proprietary"] = False
            self.drivers["codecs"] = False
            self.box_dev.set_visible(False)
        # Personalizado
        elif p == "custom":
            self.box_dev.set_visible(True)

        # Atualizar chaves gráficas
        self.switch_jwin.set_active(self.install_jwin)
        self.switch_jandroid.set_active(self.install_jandroid)
        self.box_ram.set_visible(self.install_jandroid)

        if self.selected_browser == "firefox":
            self.radio_firefox.set_active(True)
        else:
            self.radio_chromium.set_active(True)

        self._suppress_dev_all = True
        for k, sw in self.dev_switches.items():
            sw.set_active(self.dev_tools[k])
        # Reflete o estado "Instalar tudo" conforme o perfil
        self.chk_dev_all.set_active(all(self.dev_tools.values()))
        self._suppress_dev_all = False

        self.chk_prop.set_active(self.drivers["proprietary"])
        self.chk_firmware.set_active(self.drivers["firmware"])
        self.chk_codecs.set_active(self.drivers["codecs"])
        self.chk_ucode_intel.set_active(self.drivers["microcode_intel"])
        self.chk_ucode_amd.set_active(self.drivers["microcode_amd"])

    def on_jwin_toggle(self, switch, pspec):
        self.install_jwin = switch.get_active()

    def on_jandroid_toggle(self, switch, pspec):
        self.install_jandroid = switch.get_active()
        self.box_ram.set_visible(self.install_jandroid)

    def on_ram_changed(self, combo):
        self.jandroid_ram = combo.get_active_id()

    def on_browser_changed(self, radio, name):
        if radio.get_active():
            self.selected_browser = name

    def on_dev_toggle(self, switch, pspec, key):
        self.dev_tools[key] = switch.get_active()
        # Se o usuário desmarcar uma ferramenta, "Instalar tudo" deixa de valer
        if not switch.get_active() and self.chk_dev_all.get_active():
            self._suppress_dev_all = True
            self.chk_dev_all.set_active(False)
            self._suppress_dev_all = False

    def on_dev_all_toggled(self, check):
        if getattr(self, "_suppress_dev_all", False):
            return
        active = check.get_active()
        self.dev_tools = {k: active for k in self.dev_tools}
        for sw in self.dev_switches.values():
            sw.set_active(active)

    def on_theme_changed(self, combo):
        self.selected_theme = combo.get_active_id()

    def on_accent_changed(self, combo):
        self.selected_accent = combo.get_active_id()

    def on_driver_toggled(self, check, key):
        self.drivers[key] = check.get_active()

    # ==============================================================================
    # EXPORTAR RESULTADOS (Chamado pelo Ubiquity)
    # ==============================================================================
    def get_summary_data(self):
        return {
            "profile": self.selected_profile,
            "browser": self.selected_browser,
            "jwin": self.install_jwin,
            "jandroid": self.install_jandroid,
            "jandroid_ram": self.jandroid_ram,
            "theme": self.selected_theme,
            "accent": self.selected_accent,
            "dev_tools": [k for k, v in self.dev_tools.items() if v],
            "gaming": [k for k, v in self.gaming.items() if v],
            "drivers": [k for k, v in self.drivers.items() if v]
        }


class Page(plugin.Plugin):
    plugin_breadcrumb = 'alinix/text/breadcrumb'

    def __init__(self, document, *args, **kwargs):
        plugin.Plugin.__init__(self, document, *args, **kwargs)
        self.summary_written = False

    def prepare(self, next_interface, is_first):
        # Prepara a tela do plugin
        return plugin.Plugin.prepare(self, next_interface, is_first)

    def install(self, target, progress, *args, **kwargs):
        # Executa durante a cópia de arquivos do Ubiquity
        if not self.summary_written:
            self.write_summary_to_target(target)
            self.summary_written = True
        return plugin.Plugin.install(self, target, progress, *args, **kwargs)

    def write_summary_to_target(self, target):
        # Grava o sumário na partição de destino (/target/etc/alinix-install-summary.json)
        summary_data = self.ui.get_summary_data()
        
        target_dir = Path(target) / "etc"
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            summary_file = target_dir / "alinix-install-summary.json"
            summary_file.write_text(json.dumps(summary_data, indent=2))
        except Exception:
            pass
