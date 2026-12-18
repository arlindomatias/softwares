"""View transform and photos (orchestrator)."""

import pygame
import pytest

from aquarium.core import app
from aquarium.core import config as C
from aquarium.core.camera import ZOOM_MAX, Camera


def settle(cam):
    for _ in range(200):
        cam.update(1 / 60)


def test_round_trip_and_anchor_stays_under_the_mouse():
    cam = Camera()
    mouse = (900, 300)
    for factor in (1.5, 1.4, 0.8):
        before = cam.to_world(mouse)
        cam.zoom_at(mouse, factor)
        settle(cam)
        assert cam.to_world(mouse) == pytest.approx(before, abs=0.6)
    assert cam.to_screen(cam.to_world((123, 456))) == pytest.approx((123, 456))


def test_view_never_leaves_the_tank_and_reset_is_exact():
    cam = Camera()
    cam.zoom_at((5, 5), 100.0)
    settle(cam)
    assert cam.zoom == ZOOM_MAX
    for d in ((9999, 9999), (-9999, -9999)):
        cam.pan(*d)
        x, y, w, h = cam.view()
        assert x >= -1e-6 and y >= -1e-6 and x + w <= C.WIDTH + 1e-6 and y + h <= C.HEIGHT + 1e-6
    cam.reset()
    settle(cam)
    assert not cam.zoomed and cam.view() == (0, 0, C.WIDTH, C.HEIGHT)


def test_present_scales_the_visible_part():
    cam = Camera()
    cam.look_at(2.0, 400, 300, snap=True)
    scene, screen = pygame.Surface((C.WIDTH, C.HEIGHT)), pygame.Surface((C.WIDTH, C.HEIGHT))
    scene.fill((10, 20, 30))
    pygame.draw.rect(scene, (250, 0, 0), (390, 290, 20, 20))
    cam.present(scene, screen)
    assert screen.get_at((C.WIDTH // 2, C.HEIGHT // 2))[:3] == (250, 0, 0)
    assert screen.get_at((0, 0))[:3] == screen.get_at((C.WIDTH - 1, C.HEIGHT - 1))[:3] == (10, 20, 30)


def test_photo_is_saved_without_the_ui(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "SCREENSHOT_DIR", tmp_path)
    shot = tmp_path / "shot.png"
    app.run(seconds=0.5, headless=True, start_hour=12, actions="0.1:camera:2,700,400;0.3:photo;0.3:photo",
            screenshot=str(shot))
    photos = list(tmp_path.glob("photo-*.png"))
    assert len(photos) == 1 and pygame.image.load(photos[0]).get_size() == (C.WIDTH, C.HEIGHT)
