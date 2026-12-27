from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QHBoxLayout, QTextBrowser, QWidget

from i18n import tr
from modules.base import Module
from services import ai_service, windows_shell
from ui.widgets import Button, Elided, Field, clear_layout, label


class AskModule(Module):
    id, title, icon = "ask", "Ask AI", "chat"
    TINT = "accent2"

    def __init__(self, hub):
        super().__init__(hub)
        self.ai = hub.ai
        self.attachment = None
        self.answer, self.question = "", ""

        self.head = QWidget()
        head = QHBoxLayout(self.head)
        head.setContentsMargins(0, 0, 0, 0)
        self.asked = Elided(role="strong")
        self.copy = Button(icon="copy", tip=tr("Copy the answer"), kind="ghost", size=32)
        self.copy.clicked.connect(lambda: hub.copy_text(self.answer))
        new = Button(tr("New chat"), kind="ghost")
        new.clicked.connect(self._reset)
        head.addWidget(self.asked, 1)
        head.addWidget(self.copy)
        head.addWidget(new)
        self.box.addWidget(self.head)

        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(lambda u: windows_shell.open_url(u.toString()))
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.box.addWidget(self.view, 1)

        self.tags = QHBoxLayout()
        self.box.addLayout(self.tags)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.shot = Button(icon="camera", tip=tr("Attach a picture of your screen"), size=40)
        self.shot.clicked.connect(self._attach_screen)
        self.field = Field(tr("Ask anything"), "chat")
        self.field.submitted.connect(lambda _: self.send())
        self.send_button = Button(icon="send", tip=tr("Send"), kind="accent", size=40)
        self.send_button.clicked.connect(lambda: self.ai.stop() if self.ai.busy else self.send())
        row.addWidget(self.shot)
        row.addWidget(self.field, 1)
        row.addWidget(self.send_button)
        self.box.addLayout(row)

        self.quick = QWidget()
        quick = QHBoxLayout(self.quick)
        quick.setContentsMargins(0, 0, 0, 0)
        quick.setSpacing(8)
        for text, icon, tip, fn in (
                (tr("See my screen"), "camera", tr("Send a picture of this screen"), self._see_screen),
                (tr("Explain"), "clipboard", tr("Explain what you copied"), lambda: self.ai.process_clipboard("explain")),
                (tr("Fix code"), "wand", tr("Fix the code you copied"), lambda: self.ai.process_clipboard("fix")),
                (tr("Review"), "review", tr("Run a CodeRabbit review"), self.ai.run_coderabbit_review),
                ("Ralph", "sync", tr("Run the Ralph loop"), self.ai.run_ralph_loop)):
            b = Button(text, icon, tip=tip, icon_size=15)
            b.clicked.connect(lambda _=False, f=fn: f())
            quick.addWidget(b, 1)
        self.box.addWidget(self.quick)

        self.render_timer = QTimer(self, singleShot=True, interval=60)
        self.render_timer.timeout.connect(self._render)
        self.ai.started.connect(self._started)
        self.ai.chunk.connect(self._chunk)
        self.ai.finished.connect(self._finished)
        self._layout()

    def busy(self):
        return self.ai.busy

    def content_height(self):
        return (290 if self.question else 90) + (38 if self.attachment else 0)

    def opened(self):
        self._hint()

    def _hint(self):
        self.field.edit.setPlaceholderText(tr("Ask {name}", name=ai_service.PROVIDERS[self.config.get("ai_provider")].split(" (")[0]))

    def focus(self):
        self.field.edit.setFocus()

    def attach(self, name, text=None, pixmap=None):
        self.attachment = {"name": name, "text": text, "pixmap": pixmap}
        self._layout()
        self.focus()

    def _attach_screen(self):
        if self.config.get("ai_vision_enabled"):
            self.attach(tr("Picture of your screen"), pixmap=self.ai.capture_screen(self.window().screen()))
        else:
            self.ai.analyze_screen()

    def _see_screen(self):
        self.ai.analyze_screen(self.field.text(), self.window().screen())
        self.field.edit.clear()

    def send(self):
        text = self.field.text().strip()
        if self.ai.busy or not (text or self.attachment):
            return
        a, self.attachment = self.attachment or {}, None
        image = a.get("pixmap")
        if image is None and self.config.get("ai_auto_capture_screen") and self.config.get("ai_vision_enabled"):
            image = self.ai.capture_screen(self.window().screen())
        prompt = text or tr("What is this?")
        if a.get("text"):
            prompt = f"{prompt}\n\n{a['text']}"
        self.field.edit.clear()
        self.ai.ask(prompt, image, shown=text or tr("About {name}", name=a.get("name")))

    def _reset(self):
        self.ai.reset()
        self.question = self.answer = ""
        self._layout()
        self.state_changed.emit()

    def _layout(self):
        talking = bool(self.question)
        self.head.setVisible(talking)
        self.view.setVisible(talking)
        self.quick.setVisible(not talking)
        clear_layout(self.tags)
        if self.attachment:
            x = Button(icon="close", tip=tr("Remove"), kind="ghost", size=28, icon_size=13)
            x.clicked.connect(self._detach)
            self.tags.addWidget(label(tr("Attached: {name}", name=self.attachment["name"]), "small"))
            self.tags.addWidget(x)
            self.tags.addStretch()
        self.height_changed.emit()

    def _detach(self):
        self.attachment = None
        self._layout()

    def _started(self, prompt):
        self.question, self.answer = prompt, ""
        self.asked.setText(prompt)
        self.copy.setVisible(False)
        self.view.setPlainText(tr("Thinking…"))
        self.send_button.set_icon("stop")
        self.send_button.setToolTip(tr("Stop"))
        self._layout()
        self.state_changed.emit()

    def _chunk(self, text):
        self.answer += text
        if not self.render_timer.isActive():
            self.render_timer.start()

    def _render(self):
        bar = self.view.verticalScrollBar()
        follow = bar.value() >= bar.maximum() - 12
        self.view.setMarkdown(self.answer)
        if follow and self.ai.busy:
            bar.setValue(bar.maximum())

    def _finished(self, title, text):
        self.render_timer.stop()
        self.answer = text or self.answer or title
        self._render()
        self.view.verticalScrollBar().setValue(0)
        self.copy.setVisible(True)
        self.send_button.set_icon("send")
        self.send_button.setToolTip(tr("Send"))
        self.state_changed.emit()
        if not self.isVisible():
            self.hub.alerts.push(tr("{name} answered", name=title), " ".join(self.answer.split())[:140], "chat", None, "ask")
