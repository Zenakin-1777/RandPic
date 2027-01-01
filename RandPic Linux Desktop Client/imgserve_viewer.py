#!/usr/bin/env python3
"""In-memory interactive viewer for imgserve v1 (no disk image saving)."""

from __future__ import annotations

import argparse
import io
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import List, Optional

from PIL import Image, ImageTk

from imgserve_client import ImgserveClient, ImgserveError, SlidingSessionRunner, load_secret


class ImgserveViewerApp:
    def __init__(
        self,
        root: tk.Tk,
        client: ImgserveClient,
        scope: str,
        *,
        start_page: Optional[int] = None,
        page_count: Optional[int] = None,
        prefetch_ahead: int = 5,
    ) -> None:
        self.root = root
        self.client = client
        self.runner = SlidingSessionRunner(
            client,
            scope=scope,
            start_page=start_page,
            page_count=page_count,
            prefetch_ahead=max(0, prefetch_ahead),
            on_stale_reset=lambda s: self._set_status(
                f"Rescanned (410) -> new session {s.session_id[:8]}… (total {s.total})"
            ),
        )
        self._current_pil: Optional[Image.Image] = None
        self._photo: Optional[ImageTk.PhotoImage] = None

        self.root.title(f"imgserve viewer — {scope}")
        self.root.geometry("960x720")
        self.root.configure(bg="#111317")

        top = tk.Frame(root, bg="#1a1e26", padx=10, pady=8)
        top.pack(fill=tk.X)

        self.prev_btn = ttk.Button(top, text="← Prev", command=lambda: self.navigate(-1))
        self.prev_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.next_btn = ttk.Button(top, text="Next →", command=lambda: self.navigate(1))
        self.next_btn.pack(side=tk.LEFT, padx=(0, 12))

        self.status_var = tk.StringVar(value="Starting session...")
        tk.Label(
            top,
            textvariable=self.status_var,
            bg="#1a1e26",
            fg="#eef1f6",
            font=("Sans", 10),
        ).pack(side=tk.LEFT)

        self.stage = tk.Label(
            root,
            text="Click image to advance (or use Left/Right arrows / Space)",
            bg="#111317",
            fg="#9aa3b2",
            font=("Sans", 12),
        )
        self.stage.pack(fill=tk.BOTH, expand=True)
        self.stage.bind("<Button-1>", lambda _e: self.navigate(1))
        self.stage.bind("<Configure>", lambda _e: self._render_scaled_image())

        bottom = tk.Frame(root, bg="#1a1e26", padx=10, pady=6)
        bottom.pack(fill=tk.X)

        self.meta_var = tk.StringVar(value="Position: - / -")
        tk.Label(
            bottom,
            textvariable=self.meta_var,
            bg="#1a1e26",
            fg="#9aa3b2",
            font=("Sans", 9),
        ).pack(side=tk.LEFT)

        self.root.bind("<Right>", lambda _e: self.navigate(1))
        self.root.bind("<space>", lambda _e: self.navigate(1))
        self.root.bind("<Left>", lambda _e: self.navigate(-1))
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._init_session()

    def _set_status(self, msg: str) -> None:
        self.status_var.set(msg)
        self.root.update_idletasks()

    def _init_session(self) -> None:
        try:
            sess = self.runner.start()
            if sess.total <= 0:
                self._set_status("Session has 0 items")
                self._update_buttons()
                return
            res = self.runner.current_item_and_image()
            if res is None:
                self._set_status("No item loaded")
                return
            item, payload = res
            self._load_bytes_to_memory(payload.content)
            self.meta_var.set(
                f"Position: {self.runner.pos + 1} / {sess.total} | ID: {item.item_id} | Session: {sess.session_id[:8]}…"
            )
            self._set_status("Ready")
            self._update_buttons()
        except ImgserveError as exc:
            self._set_status(f"Error: {exc}")

    def _load_bytes_to_memory(self, raw_bytes: bytes) -> None:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            self._current_pil = opened.copy()
        self._render_scaled_image()

    def _render_scaled_image(self) -> None:
        if self._current_pil is None:
            return
        w = max(1, self.stage.winfo_width())
        h = max(1, self.stage.winfo_height())
        if w <= 1 or h <= 1:
            return

        img = self._current_pil
        scale = min(w / img.width, h / img.height, 1.0)
        target_w = max(1, int(img.width * scale))
        target_h = max(1, int(img.height * scale))
        if (target_w, target_h) != img.size:
            resized = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
        else:
            resized = img

        self._photo = ImageTk.PhotoImage(resized)
        self.stage.configure(image=self._photo, text="")

    def _update_buttons(self) -> None:
        sess = self.runner.session
        if not sess or sess.total <= 0:
            self.prev_btn.configure(state=tk.DISABLED)
            self.next_btn.configure(state=tk.DISABLED)
            return
        self.prev_btn.configure(state=tk.NORMAL if self.runner.pos > 0 else tk.DISABLED)
        self.next_btn.configure(state=tk.NORMAL if self.runner.pos < sess.total - 1 else tk.DISABLED)

    def navigate(self, delta: int) -> None:
        sess = self.runner.session
        if not sess or sess.total <= 0:
            return
        target = self.runner.pos + delta
        if target < 0:
            return
        if target >= sess.total:
            self._set_status("Reached end of session")
            return

        self._set_status(f"Loading position {target + 1}...")
        try:
            res = self.runner.step(delta)
            if res is None:
                self._set_status("No item at position")
                return
            item, payload = res
            self._load_bytes_to_memory(payload.content)
            sess = self.runner.session
            assert sess is not None
            self.meta_var.set(
                f"Position: {self.runner.pos + 1} / {sess.total} | ID: {item.item_id} | Session: {sess.session_id[:8]}…"
            )
            self._set_status("Ready")
            self._update_buttons()
        except ImgserveError as exc:
            self._set_status(f"Error: {exc}")

    def _on_close(self) -> None:
        try:
            self.client.close()
        finally:
            self.root.destroy()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="In-memory click-through viewer for imgserve")
    parser.add_argument("--base-url", default=os.environ.get("IMGSERVE_URL", "https://isrv.zenc.dev"))
    parser.add_argument("--secret", default=None)
    parser.add_argument("--secret-file", default=None)
    parser.add_argument("--scope", required=True)
    parser.add_argument("--start-page", type=int, default=None)
    parser.add_argument("--page-count", type=int, default=None)
    parser.add_argument("--prefetch", type=int, default=5)
    args = parser.parse_args(argv)

    secret = load_secret(args.secret, args.secret_file)
    client = ImgserveClient(args.base_url, secret)
    root = tk.Tk()
    ImgserveViewerApp(
        root,
        client,
        scope=args.scope,
        start_page=args.start_page,
        page_count=args.page_count,
        prefetch_ahead=args.prefetch,
    )
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())