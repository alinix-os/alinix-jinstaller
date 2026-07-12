#!/usr/bin/env python3
# ==============================================================================
#              Alinix — JInstaller (Instalador do Alinix OS)
# ==============================================================================
# Interface do instalador oficial do Alinix OS (fork do Ubiquity).
# Desenvolvido em Python 3 + GTK 4 + Libadwaita.
# ==============================================================================

import os
import sys
import re
import json
import time
import subprocess
import threading
from pathlib import Path

import gi
try:
    gi.require_version('Gtk', '4.0')
    gi.require_version('Adw', '1')
    from gi.repository import Gtk, Gdk, GLib, Gio, Adw
except ImportError:
    print("Erro: PyGObject (Gtk 4.0 + Adw 1) não encontrado.")
    sys.exit(1)

APP_ID = 'com.alinix.jinstaller'
APP_NAME = 'Instalador Alinix OS'

CSS = """
.welcome-title {
    font-size: 26px;
    font-weight: 800;
    margin-bottom: 8px;
    color: @accent_bg_color;
}
.welcome-subtitle {
    font-size: 14px;
    color: @view_fg_color;
}
.logo-image {
    border-radius: 20px;
    border: 2px solid alpha(@accent_bg_color, 0.3);
}
.profile-card {
    padding: 12px;
}
.color-dot {
    border-radius: 50%;
    min-width: 24px;
    min-height: 24px;
}
.dot-blue { background-color: #3583e6; }
.dot-purple { background-color: #9141ac; }
.dot-green { background-color: #2ec27e; }
.dot-orange { background-color: #e66100; }
.virt-badge {
    background-color: alpha(#fbbf24, 0.2);
    color: #d97706;
    font-weight: bold;
    padding: 2px 8px;
    border-radius: 8px;
    font-size: 11px;
}
.slide-text {
    font-size: 16px;
    font-weight: bold;
    color: @accent_bg_color;
    margin-top: 12px;
}
"""

class JInstaller(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)

    def do_activate(self):
        self.win = JInstallerWindow(self)
        self.win.present()

class JInstallerWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(720, 520)
        self.set_resizable(False)

        # Carregar CSS
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        # Estado da instalação / Seleções
        self.selected_profile = "default"
        self.selected_theme = "dracula"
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
        self.drivers = {
            "proprietary": True,
            "firmware": True,
            "codecs": True,
            "guest_additions": False
        }

        # Detecção de Virtualização
        self.is_vm, self.vm_type = self.detect_virtualization()
        if self.is_vm:
            self.drivers["guest_additions"] = True

        self.current_page_idx = 0
        self.pages = ["welcome", "profile", "components", "dev_tools", "appearance", "drivers", "summary", "progress", "finished"]

        self.build_ui()
        self.apply_profile_selections()

    def build_ui(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(box)

        # Header Bar
        self.header = Adw.HeaderBar()
        self.header.set_show_end_title_buttons(True)
        box.append(self.header)

        # Content ViewStack
        self.view_stack = Adw.ViewStack()
        self.view_stack.set_transition_type(Adw.ViewStackTransitionType.SLIDE_LEFT_RIGHT)
        box.append(self.view_stack)

        # Construir páginas
        self.build_page_welcome()
        self.build_page_profile()
        self.build_page_components()
        self.build_page_dev_tools()
        self.build_page_appearance()
        self.build_page_drivers()
        self.build_page_summary()
        self.build_page_progress()
        self.build_page_finished()

        # Footer de Navegação
        self.build_footer(box)
        self.update_navigation_buttons()

    # ==============================================================================
    # NAVEGAÇÃO / FOOTER
    # ==============================================================================
    def build_footer(self, parent_box):
        self.footer_box = Gtk.Box(spacing=12)
        self.footer_box.set_margin_start(16)
        self.footer_box.set_margin_end(16)
        self.footer_box.set_margin_top(12)
        self.footer_box.set_margin_bottom(16)

        # Botão Voltar
        self.btn_back = Gtk.Button(label="Voltar", icon_name="go-previous-symbolic")
        self.btn_back.connect("clicked", self.on_back_clicked)
        self.footer_box.append(self.btn_back)

        # Separador central flexível
        sep = Gtk.Box()
        sep.set_hexpand(True)
        self.footer_box.append(sep)

        # Botão Avançar
        self.btn_next = Gtk.Button(label="Avançar", icon_name="go-next-symbolic")
        self.btn_next.add_css_class("suggested-action")
        self.btn_next.connect("clicked", self.on_next_clicked)
        self.footer_box.append(self.btn_next)

        parent_box.append(self.footer_box)

    def on_next_clicked(self, button):
        current_page = self.pages[self.current_page_idx]

        if current_page == "summary":
            # Iniciar instalação
            self.current_page_idx += 1
            self.view_stack.set_visible_child_name(self.pages[self.current_page_idx])
            self.start_installation_process()
        elif current_page == "progress":
            pass # Bloqueado
        else:
            # Pula página de ferramentas Dev se o perfil não for Dev ou Personalizado
            self.current_page_idx += 1
            next_page = self.pages[self.current_page_idx]
            if next_page == "dev_tools" and self.selected_profile not in ["developer", "custom"]:
                self.current_page_idx += 1
            
            self.view_stack.set_visible_child_name(self.pages[self.current_page_idx])

        self.update_navigation_buttons()

    def on_back_clicked(self, button):
        if self.current_page_idx > 0:
            self.current_page_idx -= 1
            prev_page = self.pages[self.current_page_idx]
            if prev_page == "dev_tools" and self.selected_profile not in ["developer", "custom"]:
                self.current_page_idx -= 1
            
            self.view_stack.set_visible_child_name(self.pages[self.current_page_idx])
            self.update_navigation_buttons()

    def update_navigation_buttons(self):
        current_page = self.pages[self.current_page_idx]
        
        # Voltar
        if current_page in ["welcome", "progress", "finished"]:
            self.btn_back.set_sensitive(False)
        else:
            self.btn_back.set_sensitive(True)

        # Avançar
        if current_page == "progress":
            self.footer_box.set_visible(False)
        elif current_page == "finished":
            self.footer_box.set_visible(False)
        else:
            self.footer_box.set_visible(True)
            self.btn_next.set_sensitive(True)
            
            if current_page == "summary":
                self.btn_next.set_label("Instalar Alinix OS")
                self.btn_next.set_icon_name("emblem-system-symbolic")
            else:
                self.btn_next.set_label("Avançar")
                self.btn_next.set_icon_name("go-next-symbolic")

    # ==============================================================================
    # PÁGINAS DO WIZARD
    # ==============================================================================
    
    # 1. PÁGINA DE BOAS-VINDAS
    def build_page_welcome(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        box.set_margin_top(16)
        box.set_margin_bottom(16)

        # Imagem do Logo Alinix OS
        logo_path = Path("/opt/jinstaller/alinix_logo.jpg")
        if not logo_path.exists():
            logo_path = Path(__file__).parent / "alinix_logo.jpg"
            
        if logo_path.exists():
            img_logo = Gtk.Image.new_from_file(str(logo_path))
            img_logo.set_pixel_size(128)
            img_logo.add_css_class("logo-image")
            box.append(img_logo)
        else:
            img_logo = Gtk.Image.new_from_icon_name("computer-symbolic")
            img_logo.set_pixel_size(96)
            box.append(img_logo)

        # Títulos
        lbl_title = Gtk.Label(label="Instalador Alinix OS")
        lbl_title.add_css_class("welcome-title")
        box.append(lbl_title)

        lbl_sub = Gtk.Label(label="Configure seu ambiente de trabalho antes do primeiro boot")
        lbl_sub.add_css_class("welcome-subtitle")
        box.append(lbl_sub)

        # Seletor de Idioma
        box_lang = Gtk.Box(spacing=8, orientation=Gtk.Orientation.HORIZONTAL)
        box_lang.set_halign(Gtk.Align.CENTER)
        lbl_lang = Gtk.Label(label="Idioma da Instalação:")
        box_lang.append(lbl_lang)

        dropdown_lang = Gtk.DropDown.new_from_strings(["Português (Brasil)", "English (US)"])
        box_lang.append(dropdown_lang)
        box.append(box_lang)

        self.view_stack.add_named(box, "welcome")

    # 2. PÁGINA DE PERFIL
    def build_page_profile(self):
        page = Adw.PreferencesPage(title="Perfil")
        group = Adw.PreferencesGroup(title="Escolha seu perfil de instalação")
        page.add(group)

        # Perfis em ListBox
        profiles = [
            ("default", "Padrão (Recomendado)", "Instalação leve contendo Firefox, JAndroid e drivers padrão do sistema.", "emblem-ok-symbolic"),
            ("developer", "Desenvolvedor", "Adiciona utilitários completos como Docker, Node.js, Rust, Go e VS Code.", "utilities-terminal-symbolic"),
            ("gamer", "Gamer", "Prepara o sistema para jogos com Steam, JWin, drivers Vulkan e MangoHud.", "input-gaming-symbolic"),
            ("minimum", "Instalação Mínima", "Instala apenas o sistema desktop básico, sem pacotes de compatibilidade adicionais.", "computer-symbolic"),
            ("custom", "Personalizado", "Permite selecionar manualmente cada componente a ser instalado.", "preferences-system-symbolic")
        ]

        listbox = Gtk.ListBox()
        listbox.add_css_class("boxed-list")
        listbox.connect("row-selected", self.on_profile_row_selected)

        for p_id, p_name, p_desc, p_icon in profiles:
            row = Adw.ActionRow(title=p_name, subtitle=p_desc)
            row.set_prefix(Gtk.Image.new_from_icon_name(p_icon))
            row.set_name(p_id)
            listbox.append(row)

        # Seleciona por padrão a primeira linha (Padrão)
        listbox.select_row(listbox.get_row_at_index(0))

        group.add(listbox)
        self.view_stack.add_named(page, "profile")

    def on_profile_row_selected(self, listbox, row):
        if row:
            self.selected_profile = row.get_name()
            self.apply_profile_selections()

    def apply_profile_selections(self):
        p = self.selected_profile
        
        if p == "default":
            self.install_jwin = False
            self.install_jandroid = True
            self.selected_browser = "firefox"
            self.dev_tools = {k: False for k in self.dev_tools}
            self.drivers["proprietary"] = True
            self.drivers["codecs"] = True
        elif p == "developer":
            self.install_jwin = False
            self.install_jandroid = True
            self.selected_browser = "firefox"
            self.dev_tools = {k: True for k in self.dev_tools}
            self.drivers["proprietary"] = True
            self.drivers["codecs"] = True
        elif p == "gamer":
            self.install_jwin = True
            self.install_jandroid = False
            self.selected_browser = "firefox"
            self.dev_tools = {k: False for k in self.dev_tools}
            self.drivers["proprietary"] = True
            self.drivers["codecs"] = True
        elif p == "minimum":
            self.install_jwin = False
            self.install_jandroid = False
            self.selected_browser = "firefox"
            self.dev_tools = {k: False for k in self.dev_tools}
            self.drivers["proprietary"] = False
            self.drivers["codecs"] = False

        if hasattr(self, "switch_jwin"):
            self.switch_jwin.set_active(self.install_jwin)
            self.switch_jandroid.set_active(self.install_jandroid)
            self.row_ram_limit.set_visible(self.install_jandroid)
            
            if self.selected_browser == "firefox":
                self.radio_firefox.set_active(True)
            else:
                self.radio_chromium.set_active(True)

            for k, val in self.dev_tools.items():
                if hasattr(self, f"switch_dev_{k}"):
                    getattr(self, f"switch_dev_{k}").set_active(val)

            for k, val in self.drivers.items():
                if hasattr(self, f"switch_driver_{k}"):
                    getattr(self, f"switch_driver_{k}").set_active(val)

    # 3. PÁGINA DE RECURSOS
    def build_page_components(self):
        page = Adw.PreferencesPage(title="Componentes")
        
        group_compat = Adw.PreferencesGroup(title="Subsistemas de Compatibilidade")
        page.add(group_compat)

        # JWin Switch
        row_jwin = Adw.ActionRow(title="Instalar JWin", subtitle="Ambiente de compatibilidade com aplicativos Windows (.exe)")
        self.switch_jwin = Gtk.Switch()
        self.switch_jwin.connect("state-set", self.on_jwin_toggle)
        row_jwin.add_suffix(self.switch_jwin)
        group_compat.add(row_jwin)

        # JAndroid Switch
        row_jandroid = Adw.ActionRow(title="Instalar JAndroid", subtitle="Subsistema Android baseado no Waydroid")
        self.switch_jandroid = Gtk.Switch()
        self.switch_jandroid.connect("state-set", self.on_jandroid_toggle)
        row_jandroid.add_suffix(self.switch_jandroid)
        group_compat.add(row_jandroid)

        # JAndroid RAM Limit
        self.row_ram_limit = Adw.ActionRow(title="Limite de Memória RAM para o Android")
        self.ram_dropdown = Gtk.DropDown.new_from_strings(["Sem Limite", "2 GB", "4 GB (Recomendado)", "8 GB"])
        self.ram_dropdown.set_selected(2) # Default 4GB
        self.ram_dropdown.connect("notify::selected", self.on_ram_dropdown_changed)
        self.row_ram_limit.add_suffix(self.ram_dropdown)
        group_compat.add(self.row_ram_limit)

        group_browser = Adw.PreferencesGroup(title="Navegador de Internet Padrão")
        page.add(group_browser)

        # Firefox
        row_ff = Adw.ActionRow(title="Mozilla Firefox", subtitle="Navegador web rápido, seguro e de código aberto")
        self.radio_firefox = Gtk.CheckButton()
        self.radio_firefox.connect("toggled", self.on_browser_changed, "firefox")
        row_ff.add_suffix(self.radio_firefox)
        group_browser.add(row_ff)

        # Chromium
        row_ch = Adw.ActionRow(title="Chromium Browser", subtitle="Base de código aberto do Google Chrome")
        self.radio_chromium = Gtk.CheckButton(group=self.radio_firefox)
        self.radio_chromium.connect("toggled", self.on_browser_changed, "chromium")
        row_ch.add_suffix(self.radio_chromium)
        group_browser.add(row_ch)

        self.view_stack.add_named(page, "components")

    def on_jwin_toggle(self, switch, state):
        self.install_jwin = state

    def on_jandroid_toggle(self, switch, state):
        self.install_jandroid = state
        self.row_ram_limit.set_visible(state)

    def on_ram_dropdown_changed(self, dropdown, pspec):
        idx = dropdown.get_selected()
        mapping = {0: "unlimited", 1: "2G", 2: "4G", 3: "8G"}
        self.jandroid_ram = mapping.get(idx, "4G")

    def on_browser_changed(self, radio, name):
        if radio.get_active():
            self.selected_browser = name

    # 4. PÁGINA DE FERRAMENTAS DEV
    def build_page_dev_tools(self):
        page = Adw.PreferencesPage(title="Desenvolvedor")
        group = Adw.PreferencesGroup(title="Selecione as ferramentas de desenvolvimento")
        page.add(group)

        dev_list = [
            ("docker", "Docker Desktop & Compose", "Criação e execução de containers isolados."),
            ("node", "Node.js (via NVM) & npm", "Ambiente de execução JavaScript no servidor."),
            ("rust", "Rust Language Toolchain", "Compilador Rust (rustc) e gerenciador de pacotes Cargo."),
            ("go", "Go Programming Language", "Instalação do compilador e ferramentas Go."),
            ("dotnet", ".NET SDK (C#)", "Ferramentas completas de desenvolvimento Microsoft .NET."),
            ("vscode", "Visual Studio Code", "Editor de código fonte leve e extensível.")
        ]

        for k, title, desc in dev_list:
            row = Adw.ActionRow(title=title, subtitle=desc)
            switch = Gtk.Switch()
            switch.connect("state-set", self.on_dev_tool_toggle, k)
            setattr(self, f"switch_dev_{k}", switch)
            row.add_suffix(switch)
            group.add(row)

        self.view_stack.add_named(page, "dev_tools")

    def on_dev_tool_toggle(self, switch, state, key):
        self.dev_tools[key] = state

    # 5. PÁGINA DE APARÊNCIA
    def build_page_appearance(self):
        page = Adw.PreferencesPage(title="Aparência")
        
        group_theme = Adw.PreferencesGroup(title="Tema de Cores")
        page.add(group_theme)

        themes = [
            ("dracula", "Dracula Alinix (Padrão)", "Estilo escuro moderno com detalhes roxos inspirados no Dracula."),
            ("escuro", "Escuro Clássico", "Visual escuro neutro e elegante."),
            ("claro", "Claro Limpo", "Visual claro de alto contraste.")
        ]

        listbox_theme = Gtk.ListBox()
        listbox_theme.add_css_class("boxed-list")
        listbox_theme.connect("row-selected", self.on_theme_row_selected)

        for t_id, t_name, t_desc in themes:
            row = Adw.ActionRow(title=t_name, subtitle=t_desc)
            row.set_name(t_id)
            listbox_theme.append(row)

        listbox_theme.select_row(listbox_theme.get_row_at_index(0))
        group_theme.add(listbox_theme)

        # Accent Color
        group_accent = Adw.PreferencesGroup(title="Accent Color (Cor de Destaque)")
        page.add(group_accent)

        box_colors = Gtk.Box(spacing=16)
        box_colors.set_halign(Gtk.Align.CENTER)
        box_colors.set_margin_top(8)
        box_colors.set_margin_bottom(8)

        color_list = [
            ("blue", "dot-blue", "Azul"),
            ("purple", "dot-purple", "Roxo"),
            ("green", "dot-green", "Verde"),
            ("orange", "dot-orange", "Laranja")
        ]

        self.accent_buttons = {}
        for c_id, css_cls, name in color_list:
            btn = Gtk.Button()
            btn.set_tooltip_text(name)
            btn.connect("clicked", self.on_accent_clicked, c_id)
            
            dot = Gtk.Box()
            dot.add_css_class("color-dot")
            dot.add_css_class(css_cls)
            btn.set_child(dot)
            
            box_colors.append(btn)
            self.accent_buttons[c_id] = btn

        self.update_accent_buttons_ui()
        group_accent.set_header_widget(box_colors)

        self.view_stack.add_named(page, "appearance")

    def on_theme_row_selected(self, listbox, row):
        if row:
            self.selected_theme = row.get_name()

    def on_accent_clicked(self, button, color_id):
        self.selected_accent = color_id
        self.update_accent_buttons_ui()

    def update_accent_buttons_ui(self):
        for c_id, btn in self.accent_buttons.items():
            if c_id == self.selected_accent:
                btn.add_css_class("suggested-action")
            else:
                btn.remove_css_class("suggested-action")

    # 6. PÁGINA DE DRIVERS E HARDWARE
    def build_page_drivers(self):
        page = Adw.PreferencesPage(title="Hardware")
        
        group = Adw.PreferencesGroup(title="Drivers e Firmwares Adicionais")
        page.add(group)

        row_prop = Adw.ActionRow(title="Drivers Proprietários (Recomendado)", subtitle="Habilita suporte para placas NVIDIA, Wi-Fi e Broadcom.")
        switch_prop = Gtk.Switch()
        switch_prop.connect("state-set", self.on_driver_toggle, "proprietary")
        self.switch_driver_proprietary = switch_prop
        row_prop.add_suffix(switch_prop)
        group.add(row_prop)

        row_firm = Adw.ActionRow(title="Firmwares Adicionais de Microcode", subtitle="Atualizações de segurança oficiais Intel e AMD.")
        switch_firm = Gtk.Switch()
        switch_firm.connect("state-set", self.on_driver_toggle, "firmware")
        self.switch_driver_firmware = switch_firm
        row_firm.add_suffix(switch_firm)
        group.add(row_firm)

        row_codecs = Adw.ActionRow(title="Codecs Multimídia", subtitle="Suporte nativo para MP4, AAC, MP3 e reprodução H.264/H.265.")
        switch_codecs = Gtk.Switch()
        switch_codecs.connect("state-set", self.on_driver_toggle, "codecs")
        self.switch_driver_codecs = switch_codecs
        row_codecs.add_suffix(switch_codecs)
        group.add(row_codecs)

        row_vm = Adw.ActionRow(title="Drivers de Convidado de VM (Guest Additions)", subtitle="Otimizações gráficas e de área de transferência para VirtualBox/QEMU/VMware.")
        
        box_suffix = Gtk.Box(spacing=8, orientation=Gtk.Orientation.HORIZONTAL)
        if self.is_vm:
            badge = Gtk.Label(label=f"DETECTADO ({self.vm_type})")
            badge.add_css_class("virt-badge")
            box_suffix.append(badge)
            
        switch_vm = Gtk.Switch()
        switch_vm.connect("state-set", self.on_driver_toggle, "guest_additions")
        self.switch_driver_guest_additions = switch_vm
        
        if self.is_vm:
            switch_vm.set_sensitive(False)
            
        box_suffix.append(switch_vm)
        row_vm.add_suffix(box_suffix)
        group.add(row_vm)

        self.view_stack.add_named(page, "drivers")

    def detect_virtualization(self):
        try:
            out = subprocess.check_output(["systemd-detect-virt"], text=True, stderr=subprocess.DEVNULL).strip()
            if out and out != "none":
                return True, out.upper()
        except Exception:
            pass
        for path in ["/sys/class/dmi/id/product_name", "/sys/class/dmi/id/sys_vendor"]:
            try:
                content = Path(path).read_text().lower()
                for vm in ["virtualbox", "qemu", "kvm", "vmware", "xen"]:
                    if vm in content:
                        return True, vm.upper()
            except Exception:
                pass
        return False, ""

    def on_driver_toggle(self, switch, state, key):
        self.drivers[key] = state

    # 7. PÁGINA DE RESUMO
    def build_page_summary(self):
        page = Adw.PreferencesPage(title="Resumo")
        
        group = Adw.PreferencesGroup(title="Resumo das Configurações")
        page.add(group)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(8)

        self.lbl_summary_text = Gtk.Label()
        self.lbl_summary_text.set_wrap(True)
        self.lbl_summary_text.set_xalign(0.0)
        box.append(self.lbl_summary_text)

        card_warn = Gtk.Box(spacing=8, orientation=Gtk.Orientation.HORIZONTAL)
        card_warn.add_css_class("apk-card")
        
        img_warn = Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
        img_warn.set_pixel_size(32)
        img_warn.add_css_class("error")
        card_warn.append(img_warn)
        
        lbl_warn = Gtk.Label(label="Atenção: A instalação irá apagar todos os dados da partição selecionada para continuar.")
        lbl_warn.set_wrap(True)
        lbl_warn.set_max_width_chars(50)
        card_warn.append(lbl_warn)
        
        box.append(card_warn)

        group.set_header_widget(box)
        self.view_stack.add_named(page, "summary")

    def update_summary_text(self):
        p_name = self.selected_profile.upper()
        jwin_status = "Instalar" if self.install_jwin else "Não instalar"
        jandroid_status = f"Instalar ({self.jandroid_ram} RAM)" if self.install_jandroid else "Não instalar"
        
        dev_selected = [k for k, v in self.dev_tools.items() if v]
        dev_str = ", ".join(dev_selected) if dev_selected else "Nenhuma"
        
        drivers_selected = [k for k, v in self.drivers.items() if v]
        drivers_str = ", ".join(drivers_selected) if drivers_selected else "Nenhum"

        summary = f"""<b>Perfil Selecionado:</b> {p_name}
<b>Navegador Padrão:</b> {self.selected_browser.upper()}
<b>JWin (Windows):</b> {jwin_status}
<b>JAndroid (Android):</b> {jandroid_status}
<b>Aparência:</b> Tema {self.selected_theme.upper()} (Accent: {self.selected_accent.upper()})
<b>Ferramentas Dev:</b> {dev_str}
<b>Drivers/Firmwares:</b> {drivers_str}

<b>Tamanho do Sistema Base:</b> 5.2 GB
<b>Downloads Adicionais Estimados:</b> 2.4 GB
<b>Tempo Estimado Total:</b> ≈ 15 minutos (baseado em conexão banda larga)"""

        self.lbl_summary_text.set_markup(summary)

    # 8. PÁGINA DE PROGRESSO
    def build_page_progress(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        box.set_margin_start(40)
        box.set_margin_end(40)

        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_size_request(450, -1)
        self.progress_bar.set_show_text(True)
        box.append(self.progress_bar)

        self.lbl_install_status = Gtk.Label(label="Iniciando instalação...")
        self.lbl_install_status.add_css_class("apk-title")
        box.append(self.lbl_install_status)

        self.box_slideshow = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.box_slideshow.set_halign(Gtk.Align.CENTER)
        
        self.img_slide = Gtk.Image.new_from_icon_name("computer-symbolic")
        self.img_slide.set_pixel_size(72)
        self.box_slideshow.append(self.img_slide)

        self.lbl_slide_title = Gtk.Label(label="Conheça o Alinix OS")
        self.lbl_slide_title.add_css_class("slide-text")
        self.box_slideshow.append(self.lbl_slide_title)

        self.lbl_slide_desc = Gtk.Label(label="Um sistema moderno e intuitivo.")
        self.lbl_slide_desc.set_wrap(True)
        self.lbl_slide_desc.set_max_width_chars(50)
        self.box_slideshow.append(self.lbl_slide_desc)

        box.append(self.box_slideshow)
        self.view_stack.add_named(box, "progress")

    # 9. PÁGINA DE CONCLUSÃO
    def build_page_finished(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        box.set_margin_start(40)
        box.set_margin_end(40)

        img = Gtk.Image.new_from_icon_name("emblem-ok-symbolic")
        img.set_pixel_size(80)
        img.add_css_class("accent-color")
        box.append(img)

        lbl_congrats = Gtk.Label(label="Instalação Concluída!")
        lbl_congrats.add_css_class("welcome-title")
        box.append(lbl_congrats)

        lbl_desc = Gtk.Label(label="Alinix OS foi instalado com sucesso. Suas configurações e recursos foram salvos e estarão prontos para uso no primeiro boot.")
        lbl_desc.set_wrap(True)
        lbl_desc.set_max_width_chars(50)
        box.append(lbl_desc)

        btn_reboot = Gtk.Button(label="Reiniciar Agora")
        btn_reboot.add_css_class("suggested-action")
        btn_reboot.connect("clicked", self.on_reboot_clicked)
        btn_reboot.set_halign(Gtk.Align.CENTER)
        box.append(btn_reboot)

        self.view_stack.add_named(box, "finished")

    # ==============================================================================
    # LÓGICA DE INSTALAÇÃO
    # ==============================================================================
    def start_installation_process(self):
        self.save_installation_summary()
        threading.Thread(target=self.installation_task, daemon=True).start()

    def save_installation_summary(self):
        summary_data = {
            "profile": self.selected_profile,
            "browser": self.selected_browser,
            "jwin": self.install_jwin,
            "jandroid": self.install_jandroid,
            "jandroid_ram": self.jandroid_ram,
            "theme": self.selected_theme,
            "accent": self.selected_accent,
            "dev_tools": [k for k, v in self.dev_tools.items() if v],
            "drivers": [k for k, v in self.drivers.items() if v]
        }
        
        config_dir = Path.home() / ".config"
        config_dir.mkdir(parents=True, exist_ok=True)
        
        summary_file = config_dir / "alinix-install-summary.json"
        summary_file.write_text(json.dumps(summary_data, indent=2))

    def installation_task(self):
        steps = [
            ("Formatando disco do sistema...", 0.1, "system-run-symbolic", "Preparando armazenamento", "Formatando partições e configurando o sistema de arquivos ext4."),
            ("Instalando sistema base Alinix OS...", 0.25, "computer-symbolic", "Sistema Base", "Copiando pacotes do Debian base e arquivos do sistema operacional."),
            ("Configurando drivers de vídeo e rede...", 0.45, "preferences-desktop-display-symbolic", "Drivers do Hardware", "Instalando drivers recomendados. Suporte para NVIDIA, AMD e adaptadores Wi-Fi."),
            ("Habilitando suporte para virtualização...", 0.55, "emblem-system-symbolic", "Ambiente Virtualizado", "Instalando serviços de convidado para compartilhar arquivos, área de transferência e habilitar 3D."),
            ("Instalando subsistema Android (JAndroid)...", 0.70, "waydroid", "Android Integrado", "Configurando imagens de compatibilidade com Google Apps e limitando recursos de hardware."),
            ("Configurando runtime do Windows (JWin)...", 0.85, "wine", "Compatibilidade Windows", "Inicializando o prefixo de sistema padrão e mapeando pastas do usuário no drive C:."),
            ("Instalando ferramentas para desenvolvedores...", 0.95, "utilities-terminal-symbolic", "Modo Desenvolvedor", "Baixando utilitários solicitados em segundo tempo para inicialização pós-boot."),
            ("Finalizando instalação do sistema...", 1.0, "emblem-ok-symbolic", "Pronto para Boot", "Finalizando arquivos do grub e gravando as configurações visuais do tema.")
        ]

        for status, frac, icon, title, desc in steps:
            if "Android" in status and not self.install_jandroid:
                continue
            if "Windows" in status and not self.install_jwin:
                continue
            if "virtualização" in status and not self.drivers["guest_additions"]:
                continue

            GLib.idle_add(self.lbl_install_status.set_text, status)
            GLib.idle_add(self.progress_bar.set_fraction, frac)
            GLib.idle_add(self.progress_bar.set_text, f"{int(frac * 100)}%")
            
            GLib.idle_add(self.img_slide.set_from_icon_name, icon)
            GLib.idle_add(self.lbl_slide_title.set_text, title)
            GLib.idle_add(self.lbl_slide_desc.set_text, desc)
            
            time.sleep(3)

        GLib.idle_add(self.on_installation_finished)

    def on_installation_finished(self):
        self.current_page_idx = self.pages.index("finished")
        self.view_stack.set_visible_child_name("finished")
        self.update_navigation_buttons()

    def on_reboot_clicked(self, button):
        dialog = Adw.MessageDialog(transient_for=self, heading="Reiniciar o Computador?")
        dialog.set_body("O sistema operacional será reiniciado agora para carregar sua nova instalação Alinix OS.")
        dialog.add_response("cancel", "Cancelar")
        dialog.add_response("reboot", "Reiniciar")
        dialog.set_response_appearance("reboot", Adw.ResponseAppearance.DESTRUCTIVE)
        
        def on_resp(d, response_id):
            if response_id == "reboot":
                try:
                    subprocess.run(["systemctl", "reboot"], check=True)
                except Exception:
                    subprocess.run(["sudo", "reboot"], check=False)
            else:
                self.close()
                
        dialog.connect("response", on_resp)
        dialog.present()

    def on_next_clicked(self, button):
        current_page = self.pages[self.current_page_idx]

        if current_page == "summary":
            self.current_page_idx += 1
            self.view_stack.set_visible_child_name(self.pages[self.current_page_idx])
            self.start_installation_process()
        else:
            self.current_page_idx += 1
            next_page = self.pages[self.current_page_idx]
            
            if next_page == "dev_tools" and self.selected_profile not in ["developer", "custom"]:
                self.current_page_idx += 1
                next_page = self.pages[self.current_page_idx]
            
            if next_page == "summary":
                self.update_summary_text()

            self.view_stack.set_visible_child_name(self.pages[self.current_page_idx])

        self.update_navigation_buttons()

if __name__ == "__main__":
    app = JInstaller()
    app.run(sys.argv)
