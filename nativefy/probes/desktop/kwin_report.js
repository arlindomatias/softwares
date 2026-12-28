print("PROBE cursor", workspace.cursorPos.x, workspace.cursorPos.y);
workspace.windowList().forEach(w => print("PROBE window", w.caption, Math.round(w.frameGeometry.x), Math.round(w.frameGeometry.y)));
