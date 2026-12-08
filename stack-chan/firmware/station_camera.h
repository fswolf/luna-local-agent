#pragma once
#include <stddef.h>
#include <stdint.h>

// The CoreS3's GC0308 camera, one JPEG at a time. Pins and settings are
// M5Stack's own (docs.m5stack.com, StackChan Camera). The camera shares the
// internal I2C bus with touch, the RTC and power, so it's switched on for
// each picture and off again, on the main loop's thread, and the bus is
// handed back to M5Unified after.
namespace station_camera {
// One picture as JPEG (malloc'd: free() it), or nullptr. Blocks for about
// half a second; call it from the loop, not from the voice worker.
uint8_t* snap(size_t& length, uint8_t quality = 80);
} // namespace station_camera
