#include "station_camera.h"

#include <M5Unified.h>
#include <esp_camera.h>
#include <img_converters.h>

namespace station_camera {
namespace {
camera_config_t config() {
    camera_config_t c{};
    c.pin_pwdn = -1;
    c.pin_reset = -1;
    c.pin_xclk = -1;                 // no XCLK pin on the CoreS3
    c.pin_sccb_sda = 12;
    c.pin_sccb_scl = 11;
    c.pin_d7 = 47; c.pin_d6 = 48; c.pin_d5 = 16; c.pin_d4 = 15;
    c.pin_d3 = 42; c.pin_d2 = 41; c.pin_d1 = 40; c.pin_d0 = 39;
    c.pin_vsync = 46;
    c.pin_href = 38;
    c.pin_pclk = 45;
    c.xclk_freq_hz = 20000000;
    c.ledc_timer = LEDC_TIMER_0;
    c.ledc_channel = LEDC_CHANNEL_0;
    c.pixel_format = PIXFORMAT_RGB565;  // the GC0308 has no JPEG of its own: encoded below
    c.frame_size = FRAMESIZE_VGA;
    c.jpeg_quality = 0;
    c.fb_count = 1;
    c.fb_location = CAMERA_FB_IN_PSRAM;
    c.grab_mode = CAMERA_GRAB_LATEST;
    c.sccb_i2c_port = -1;
    return c;
}
}  // namespace

uint8_t* snap(size_t& length, uint8_t quality) {
    length = 0;
    const i2c_port_t port = M5.In_I2C.getPort();
    const int sda = M5.In_I2C.getSDA(), scl = M5.In_I2C.getSCL();
    M5.In_I2C.release();                       // the camera's driver takes the bus for the picture
    camera_config_t c = config();
    uint8_t* jpeg = nullptr;
    if (esp_camera_init(&c) == ESP_OK) {
        // the first frames come up dark while the sensor's exposure settles
        for (int i = 0; i < 4; ++i) {
            camera_fb_t* skip = esp_camera_fb_get();
            if (skip) esp_camera_fb_return(skip);
        }
        if (camera_fb_t* fb = esp_camera_fb_get()) {
            if (!frame2jpg(fb, quality, &jpeg, &length)) { jpeg = nullptr; length = 0; }
            esp_camera_fb_return(fb);
        }
        esp_camera_deinit();
    }
    M5.In_I2C.begin(port, sda, scl);           // touch, the RTC and power again
    return jpeg;
}
}  // namespace station_camera
