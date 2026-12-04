"""Windows-specific WebView2 adapter. No filesystem or execution bridge is exposed to page scripts."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import threading
import webbrowser

from meloshelf.desktop import (RUNTIME_URL, bootstrap_document, clamp_placement, external_allowed, navigation_allowed,
                               runtime_version, splash_markup)

log = logging.getLogger(__name__)


def icon_path():
    return Path(__file__).parent/'presentation'/'web'/'brand'/'MeloShelf.ico'


def set_splash_frame(window, splash):
    """Change only the startup sheet's chrome, retaining normal placement and state."""
    from System.Windows.Forms import FormBorderStyle, FormWindowState
    form = window.native
    style = getattr(FormBorderStyle, 'None') if splash else FormBorderStyle.Sizable
    if form.FormBorderStyle == style:
        return
    state = form.WindowState
    bounds = form.RestoreBounds if state != FormWindowState.Normal else form.Bounds
    if state != FormWindowState.Normal:
        form.WindowState = FormWindowState.Normal
    form.FormBorderStyle = style
    form.ShowIcon = not splash
    form.Bounds = bounds
    form.WindowState = state
    form.frameless = window.frameless = splash


def runtime_recovery(folder, theme='dark'):
    """The renderer is unavailable: a full native recovery window, never an automatic browser fallback."""
    import tkinter as tk
    root = tk.Tk()
    root.title('MeloShelf')
    root.geometry('900x640')
    root.minsize(320, 400)
    bg, fg, muted = ('#151115', '#f5eff3', '#bdb1b9') if theme == 'dark' else ('#f6f3f5', '#241b22', '#71616e')
    root.configure(bg=bg)
    if icon_path().is_file():
        root.iconbitmap(str(icon_path()))
    group = tk.Frame(root, bg=bg)
    group.place(relx=.5, rely=.5, anchor='center')
    image = tk.PhotoImage(file=str(icon_path().with_suffix('.png'))).subsample(4)
    tk.Label(group, image=image, bg=bg).pack(pady=8)
    tk.Label(group, text='MeloShelf', bg=bg, fg=fg, font=('Segoe UI', 20, 'bold')).pack(pady=8)
    message = tk.Label(group, text='MeloShelf needs the Microsoft Edge WebView2 Runtime.\nInstall the Evergreen Runtime from Microsoft, then choose Retry.',
                       bg=bg, fg=muted, font=('Segoe UI', 11), wraplength=520)
    message.pack(pady=8)
    result = [False]
    def retry():
        if runtime_version():
            result[0] = True
            root.destroy()
        else:
            message.configure(text='WebView2 Runtime is still unavailable. Install the Evergreen Runtime from Microsoft, then retry.')
    actions = tk.Frame(group, bg=bg)
    actions.pack(pady=8)
    buttons = []
    for label, action in [('Install WebView2', lambda: webbrowser.open(RUNTIME_URL)), ('Retry', retry),
                          ('Diagnostic log', lambda: os.startfile(folder/'meloshelf.log')), ('Exit', root.destroy)]:
        buttons.append(tk.Button(actions, text=label, command=action))
    footer = tk.Label(root, text='by Mélo Technology', bg=bg, fg=muted, font=('Segoe UI', 12))
    def arrange(_event=None):
        columns = 2 if root.winfo_width() < 650 else 4
        message.configure(wraplength=max(200, min(520, root.winfo_width()-48)))
        for i, button in enumerate(buttons):
            button.grid(row=i//columns, column=i%columns, padx=4, pady=4, sticky='ew')
        if root.winfo_height() >= 560:
            footer.place(relx=.5, rely=1, y=-32, anchor='s')
        else:
            footer.place_forget()
    root.bind('<Configure>', arrange)
    arrange()
    root.mainloop()
    return result[0]


class NativePanel:
    """Immediate first paint and recovery controls in the same window as the WebView."""
    def __init__(self, host):
        from System import Action
        from System.Drawing import ColorTranslator, Font, FontStyle, Image, Point, Size
        from System.Windows.Forms import Panel, Label, PictureBox, PictureBoxSizeMode, DockStyle, Button, FlowLayoutPanel
        self.host, self.form = host, host.window.native
        self.Action, self.Point, self.Size = Action, Point, Size
        dark = host.theme == 'dark'
        bg = '#151115' if dark else '#f6f3f5'
        fg = '#f5eff3' if dark else '#241b22'
        muted = '#bdb1b9' if dark else '#71616e'
        self.panel = Panel()
        self.panel.Name = 'MeloShelfStartup'
        self.panel.Dock = DockStyle.Fill
        self.panel.BackColor = ColorTranslator.FromHtml(bg)
        self.group = Panel()
        self.group.Name = 'MeloShelfSplashBrand'
        self.picture = PictureBox()
        self.picture.SizeMode = PictureBoxSizeMode.Zoom
        if icon_path().with_suffix('.png').is_file():
            self.picture.Image = Image.FromFile(str(icon_path().with_suffix('.png')))
        self.title = Label()
        self.title.Text = 'MeloShelf'
        self.title.ForeColor = ColorTranslator.FromHtml(fg)
        self.title.Font = Font('Segoe UI', 21, FontStyle.Bold)
        from System.Drawing import ContentAlignment
        self.title.TextAlign = ContentAlignment.MiddleCenter
        self.group.Controls.Add(self.picture)
        self.group.Controls.Add(self.title)
        self.footer = Label()
        self.footer.Text = 'by Mélo Technology'
        self.footer.Name = 'MeloShelfSplashFooter'
        self.footer.Font = Font('Segoe UI', 12)
        self.footer.ForeColor = ColorTranslator.FromHtml(muted)
        self.footer.TextAlign = ContentAlignment.MiddleCenter
        self.message = Label()
        self.message.ForeColor = ColorTranslator.FromHtml(fg)
        self.message.Font = Font('Segoe UI', 11)
        self.message.TextAlign = ContentAlignment.MiddleCenter
        self.message.Visible = False
        self.actions = FlowLayoutPanel()
        self.actions.Visible = False
        self.actions.WrapContents = True
        self.buttons = []
        for label, action in [('Retry', self.retry), ('Diagnostic log', self.open_log), ('Exit', host.window.destroy)]:
            button = Button()
            button.Text = label
            button.ForeColor = ColorTranslator.FromHtml(fg)
            button.BackColor = ColorTranslator.FromHtml('#262027' if dark else '#f4f0f3')
            button.UseVisualStyleBackColor = False
            button.AutoSize = True
            button.MinimumSize = Size(88, 40)
            button.Font = Font('Segoe UI', 10)
            button.Click += lambda _s, _e, fn=action: fn()
            self.actions.Controls.Add(button)
            self.buttons.append(button)
        for control in (self.group, self.footer, self.message, self.actions):
            self.panel.Controls.Add(control)
        self.form.Controls.Add(self.panel)
        self.panel.BringToFront()
        self.panel.Resize += self.layout
        self.form.Shown += self.layout
        self.layout()

    def invoke(self, fn):
        if not self.form.IsDisposed:
            if self.form.InvokeRequired:
                self.form.BeginInvoke(self.Action(fn))
            else:
                fn()

    def layout(self, *_):
        scale = self.form.DeviceDpi / 96
        width, height = self.panel.ClientSize.Width, self.panel.ClientSize.Height
        gw, gh, logo = int(320*scale), int(152*scale), int(96*scale)
        self.group.Size = self.Size(gw, gh)
        self.group.Location = self.Point((width-gw)//2, (height-gh)//2)
        self.picture.Size = self.Size(logo, logo)
        self.picture.Location = self.Point((gw-logo)//2, 0)
        self.title.Size = self.Size(gw, int(40*scale))
        self.title.Location = self.Point(0, int(112*scale))
        self.footer.Size = self.Size(width, int(24*scale))
        self.footer.Location = self.Point(0, height-int(56*scale))
        self.message.Size = self.Size(max(200, width-int(64*scale)), int(96*scale))
        self.message.Location = self.Point(int(32*scale), height//2)
        self.actions.Size = self.Size(min(width-int(32*scale), int(360*scale)), int(104*scale))
        self.actions.Location = self.Point((width-self.actions.Width)//2, height//2+int(100*scale))
        recovering = self.message.Visible
        self.picture.Visible = self.footer.Visible = not recovering
        if recovering:
            self.group.Size = self.Size(width, int(40*scale))
            self.group.Location = self.Point(0, int(16*scale))
            self.title.Size = self.Size(width, int(40*scale))
            self.title.Location = self.Point(0, 0)
            self.message.Location = self.Point(int(24*scale), int(64*scale))
            self.message.Size = self.Size(width-int(48*scale), max(int(64*scale), height-int(192*scale)))
            self.actions.Location = self.Point((width-self.actions.Width)//2, height-int(120*scale))
        else:
            log.info('Splash geometry viewport=%sx%s group=%s,%s,%s,%s dpi=%s', width, height,
                     self.group.Left, self.group.Top, gw, gh, self.form.DeviceDpi)

    def hide(self):
        self.invoke(lambda: setattr(self.panel, 'Visible', False))

    def show_main(self):
        def show():
            set_splash_frame(self.host.window, False)
            self.panel.Visible = False
        self.invoke(show)

    def recovery(self, message):
        def show():
            set_splash_frame(self.host.window, False)
            self.panel.Visible = True
            self.panel.BringToFront()
            self.message.Text = message
            self.message.Visible = self.actions.Visible = True
            self.layout()
        self.invoke(show)

    def waiting(self, message):
        self.recovery(message)
        self.invoke(lambda: [setattr(button, 'Enabled', False) for button in self.buttons])

    def retry(self):
        set_splash_frame(self.host.window, True)
        self.message.Visible = self.actions.Visible = False
        self.layout()
        self.host.begin()

    def open_log(self):
        os.startfile(self.host.folder/'meloshelf.log')


def run_window(host, instance, *, debug_port=None):
    import webview
    import clr
    clr.AddReference('System.Windows.Forms')
    clr.AddReference('System.Drawing')
    from System import Action
    from System.Drawing import Point, Size
    from System.Windows.Forms import Screen, FormWindowState
    host.folder.mkdir(parents=True, exist_ok=True)
    placement_file = host.folder/'window.json'
    try:
        placement = json.loads(placement_file.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        placement = {}
    webview.settings.update(ALLOW_FILE_URLS=False, ALLOW_DOWNLOADS=True, OPEN_EXTERNAL_LINKS_IN_BROWSER=False,
                            OPEN_DEVTOOLS_IN_DEBUG=False, REMOTE_DEBUGGING_PORT=debug_port)
    host.start_pending = True
    splash, host.bootstrap_url = bootstrap_document(host.theme)
    host.window = webview.create_window('MeloShelf', html=splash, width=1280, height=820, min_size=(320, 400),
                                       background_color='#151115' if host.theme=='dark' else '#f6f3f5', text_select=True,
                                       zoomable=True, frameless=True, easy_drag=False, shadow=False)
    handlers = []  # Keep .NET delegate targets alive for the lifetime of the window.
    def setup():
        form = host.window.native
        form.ShowIcon = False
        def pick_dialog(kind):
            # Show the OS dialog on the owning STA UI thread. No extra launcher,
            # stdout protocol, or script-visible filesystem bridge is needed.
            if kind not in ('source', 'dest', 'folder', 'open', 'save'):
                raise ValueError('Unsupported file dialog')
            from System.Windows.Forms import OpenFileDialog, SaveFileDialog, FolderBrowserDialog, DialogResult
            result, errors = [], []
            def choose():
                dialog = None
                try:
                    if kind in ('source', 'dest', 'folder'):
                        dialog = FolderBrowserDialog()
                        dialog.Description = ('Choose the folder with your music' if kind == 'source' else
                                              'Choose where the organized music goes' if kind == 'dest' else
                                              'Choose a new restore profile folder')
                        dialog.ShowNewFolderButton = kind != 'source'
                    else:
                        dialog = SaveFileDialog() if kind == 'save' else OpenFileDialog()
                        dialog.Title = 'Save library backup' if kind == 'save' else 'Choose library backup'
                        dialog.Filter = 'MeloShelf backup (*.zip)|*.zip'
                        dialog.DefaultExt = 'zip'
                        dialog.RestoreDirectory = True
                    if dialog.ShowDialog(form) == DialogResult.OK:
                        result.append(str(dialog.SelectedPath if kind in ('source', 'dest', 'folder') else dialog.FileName))
                except Exception as error:
                    errors.append(error)
                finally:
                    if dialog is not None:
                        dialog.Dispose()
            form.Invoke(Action(choose))
            if errors:
                raise OSError('The native file dialog could not open') from errors[0]
            return result[0] if result else ''
        host.pick_dialog = pick_dialog
        areas = [(s.WorkingArea.X, s.WorkingArea.Y, s.WorkingArea.Width, s.WorkingArea.Height) for s in Screen.AllScreens]
        rect = clamp_placement(placement, areas)
        form.Location = Point(rect['x'], rect['y'])
        form.Size = Size(rect['width'], rect['height'])
        if rect['maximized']:
            form.WindowState = FormWindowState.Maximized
        host.panel = NativePanel(host)
        browser = form.browser
        control = browser.webview
        def navigate(_sender, args):
            if not navigation_allowed(str(args.Uri), host.origin, host.bootstrap_url):
                args.Cancel = True
                if args.IsUserInitiated and external_allowed(str(args.Uri)):
                    webbrowser.open(str(args.Uri))
        def initialized(sender, args):
            if not args.IsSuccess:
                host.recovery('WebView2 could not start. Repair or install the Evergreen Runtime, then retry. Your library is safe.')
                return
            core = sender.CoreWebView2
            core.NewWindowRequested -= browser.on_new_window_request
            def popup(_sender, event):
                event.Handled = True
                if event.IsUserInitiated and external_allowed(str(event.Uri)):
                    webbrowser.open(str(event.Uri))
            def download(_sender, event):
                if not navigation_allowed(str(event.DownloadOperation.Uri), host.origin):
                    event.Cancel = True
            core.NewWindowRequested += popup
            core.FrameNavigationStarting += navigate
            core.DownloadStarting -= browser.on_download_starting
            def guarded_download(sender, event):
                download(sender, event)
                if not event.Cancel:
                    browser.on_download_starting(sender, event)
            core.DownloadStarting += guarded_download
            core.Settings.IsBuiltInErrorPageEnabled = False
            handlers.extend([popup, download, guarded_download])
        control.NavigationStarting += navigate
        control.CoreWebView2InitializationCompleted += initialized
        handlers.extend([navigate, initialized])
        def focus():
            def activate():
                if form.WindowState == FormWindowState.Minimized:
                    form.WindowState = FormWindowState.Normal
                form.Show()
                form.Activate()
                form.TopMost = True
                form.TopMost = False
            if not form.IsDisposed:
                form.BeginInvoke(Action(activate))
        instance.listen(focus)
        def save(_sender=None, _args=None):
            bounds = form.RestoreBounds if form.WindowState != FormWindowState.Normal else form.Bounds
            data = {'x':bounds.X, 'y':bounds.Y, 'width':bounds.Width, 'height':bounds.Height,
                    'maximized':form.WindowState == FormWindowState.Maximized}
            temp = placement_file.with_suffix('.tmp')
            temp.write_text(json.dumps(data), encoding='utf-8')
            temp.replace(placement_file)
        host.window.events.closing += lambda: save()
        handlers.extend([save, focus])
        host.host_ready = True
        host.ui_ready.set()
    host.window.events.before_show += setup
    host.window.events.loaded += host.loaded
    host.window.events.closing += host.close_requested
    host.window.events.closed += lambda: host.closed.set()
    def start_backend():
        try:
            if host.ui_ready.wait(15) and not host.closed.is_set() and not host.closing:
                host.begin()
            elif not host.closed.is_set() and not host.closing:
                log.error('Native host setup did not complete')
                host.start_pending = False
                host.window.destroy()
        finally:
            host.start_pending = False
    try:
        webview.start(start_backend, gui='edgechromium', debug=bool(debug_port), private_mode=False,
                      storage_path=str(host.folder/'webview'), icon=str(icon_path()))
        if not host.host_ready:
            log.error('Native host initialization did not finish; backend was not started')
            return 5
    except Exception:
        log.exception('Native WebView host failed')
        runtime_recovery(host.folder, host.theme)
        return 5
    return 0
