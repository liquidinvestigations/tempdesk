"""Where the Turnstile click lands on the screen."""

from tempdesk_browser import turnstile


def test_css_point_plus_measured_origin():
    assert turnstile.screen_point((56.0, 124.0), (68, 200, 1170, 672, 1.0)) == (124, 324)


def test_device_pixel_ratio_scales_css_pixels():
    assert turnstile.screen_point((0.0, 0.0), (100, 100, 1000, 600, 2.0)) == (200, 200)
