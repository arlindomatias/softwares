workspace.windowList().filter(w => w.caption == "probe-wl").forEach(w => {
  w.frameGeometry = {x: workspace.cursorPos.x, y: workspace.cursorPos.y, width: w.frameGeometry.width, height: w.frameGeometry.height};
});
