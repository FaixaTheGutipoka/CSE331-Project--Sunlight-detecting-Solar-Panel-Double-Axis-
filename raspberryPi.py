"""
Raspberry Pi 5 solar tracker + voltage logger (no Arduino).
- Reads analogs from MCP3008 via SPI (panel voltage + two LDRs).
- Drives 2x servos via pigpio hardware PWM.
- Pushes voltage readings to Google Firestore at a fixed interval.

Requirements:
  sudo apt-get install -y pigpio python3-pigpio python3-spidev
  pip install firebase-admin

Make sure 'pigpiod' is running:
  sudo systemctl enable pigpiod
  sudo systemctl start pigpiod
"""

import os
import sys
import time
import math
from typing import Optional

# ---------- Firestore ----------
import firebase_admin
from firebase_admin import credentials, firestore

# ---------- SPI / MCP3008 ----------
import spidev

# ---------- Servos (hardware PWM) ----------
import pigpio


# --- USER SETTINGS ------


# Firestore
SERVICE_ACCOUNT_KEY_PATH = "/home/faixa/Downloads/cse331-77111-firebase-adminsdk-fbsvc-74100017d0.json"
FIRESTORE_COLLECTION = "voltage"
FIRESTORE_SEND_INTERVAL_SEC = 2.0

# MCP3008 (SPI0 CE0)
SPI_BUS = 0
SPI_DEVICE = 0
SPI_MAX_SPEED_HZ = 1_000_000  # 1 MHz is plenty for MCP3008
SPI_MODE = 0

# ADC channels
ADC_CH_VOLT = 0  # panel voltage through divider
ADC_CH_LDR_LEFT = 1
ADC_CH_LDR_RIGHT = 2

# ADC / voltage math
ADC_BITS = 10
ADC_MAX = (1 << ADC_BITS) - 1  
VREF = 3.300  
DIVIDER_FACTOR = 5.128  # (V_in = V_out * factor)

# Servos (pigpio)
AZIMUTH_SERVO_GPIO = 12    
ELEVATION_SERVO_GPIO = 13  

# Servo pulse limits (tune for your servos/geometry)
SERVO_MIN_US = 500
SERVO_MAX_US = 2500
SERVO_NEUTRAL_US = 1500

# Servo motion config
AZIMUTH_START_DEG = 90.0
ELEVATION_START_DEG = 45.0

AZIMUTH_MIN_DEG = 0.0
AZIMUTH_MAX_DEG = 180.0
ELEVATION_MIN_DEG = 0.0
ELEVATION_MAX_DEG = 180.0

AZIMUTH_STEP_DEG = 1.0      # per update if error exceeds deadband
ELEVATION_STEP_DEG = 1.0

LDR_DEADBAND = 25           # ADC counts; ignore small differences to reduce jitter
CONTROL_PERIOD_SEC = 0.10   # how often we evaluate and move servos

VOLTAGE_MIN_OK = 0.0
VOLTAGE_MAX_OK = 100.0


# --- Utility Functions ---


def map_deg_to_us(deg: float) -> int:
    """Map degrees [0..180] to pulse width microseconds."""
    deg_clamped = max(0.0, min(180.0, deg))
    pw = SERVO_MIN_US + (SERVO_MAX_US - SERVO_MIN_US) * (deg_clamped / 180.0)
    return int(round(pw))


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))



class MCP3008:
    def __init__(self, bus: int = 0, device: int = 0, max_speed_hz: int = 1_000_000, mode: int = 0):
        self.spi = spidev.SpiDev()
        self.spi.open(bus, device)
        self.spi.max_speed_hz = max_speed_hz
        self.spi.mode = mode


    def read(self, ch: int) -> int:
        """Read single-ended channel 0..7, return 0..1023."""
        if not (0 <= ch <= 7):
            raise ValueError("MCP3008 channel must be 0..7")

        tx = [1, (8 + ch) << 4, 0]
        rx = self.spi.xfer2(tx)

        value = ((rx[1] & 3) << 8) | rx[2]
        return value

    def close(self):
        try:
            self.spi.close()
        except Exception:
            pass


# --- Servo Controller ----

class ServoPair:
    def __init__(self, gpio_az: int, gpio_el: int):

        self.pi = pigpio.pi()
        if not self.pi.connected:

            os.system("sudo pigpiod")
            time.sleep(0.5)
            self.pi = pigpio.pi()
            if not self.pi.connected:
                print("❌ Could not connect to pigpio daemon. Start it with 'sudo systemctl start pigpiod'.")
                sys.exit(1)

        self.gpio_az = gpio_az
        self.gpio_el = gpio_el


        self.azimuth_deg = AZIMUTH_START_DEG
        self.elevation_deg = ELEVATION_START_DEG

        self.set_servo_deg(self.gpio_az, self.azimuth_deg)
        self.set_servo_deg(self.gpio_el, self.elevation_deg)

    def set_servo_deg(self, gpio: int, deg: float):
        pw = map_deg_to_us(deg)
        self.pi.set_servo_pulsewidth(gpio, pw)

    def set_azimuth(self, deg: float):
        self.azimuth_deg = clamp(deg, AZIMUTH_MIN_DEG, AZIMUTH_MAX_DEG)
        self.set_servo_deg(self.gpio_az, self.azimuth_deg)

    def set_elevation(self, deg: float):
        self.elevation_deg = clamp(deg, ELEVATION_MIN_DEG, ELEVATION_MAX_DEG)
        self.set_servo_deg(self.gpio_el, self.elevation_deg)

    def stop(self):
        # Stop sending pulses (frees the pins)
        try:
            self.pi.set_servo_pulsewidth(self.gpio_az, 0)
            self.pi.set_servo_pulsewidth(self.gpio_el, 0)
            self.pi.stop()
        except Exception:
            pass


# --- Firestore -----------


def init_firestore():
    try:
        cred = credentials.Certificate(SERVICE_ACCOUNT_KEY_PATH)
        firebase_admin.initialize_app(cred)
        db = firestore.client()
        print("✅ Connected to Firebase.")
        return db
    except Exception as e:
        print(f"❌ Error connecting to Firebase: {e}")
        sys.exit(1)


def firestore_send_voltage(db, v: float):
    data = {
        "voltage": float(v),
        "timestamp": firestore.SERVER_TIMESTAMP,
    }
    db.collection(FIRESTORE_COLLECTION).add(data)


# --- Main Control Loop ---


def main():
    print("🚀 Raspberry Pi 5 Solar Tracker + Firestore Logger (SPI + pigpio)")

    # Init subsystems
    db = init_firestore()
    adc = MCP3008(bus=SPI_BUS, device=SPI_DEVICE, max_speed_hz=SPI_MAX_SPEED_HZ, mode=SPI_MODE)
    servos = ServoPair(gpio_az=AZIMUTH_SERVO_GPIO, gpio_el=ELEVATION_SERVO_GPIO)

    last_send = 0.0
    try:
        while True:
            loop_start = time.time()

            # --- Read sensors ---
            try:
                raw_v = adc.read(ADC_CH_VOLT)
                raw_left = adc.read(ADC_CH_LDR_LEFT)
                raw_right = adc.read(ADC_CH_LDR_RIGHT)
            except Exception as e:
                print(f"❌ ADC read failed: {e}")
                time.sleep(0.2)
                continue

            # Convert panel voltage (via divider on CH0)
            v_out = (raw_v / ADC_MAX) * VREF
            v_in = v_out * DIVIDER_FACTOR

            # --- Simple 2-LDR tracking: move toward brighter side ---
            diff = int(raw_left) - int(raw_right)


            if abs(diff) > LDR_DEADBAND:
                if diff > 0:
                    servos.set_azimuth(servos.azimuth_deg - AZIMUTH_STEP_DEG)
                else:

                    servos.set_azimuth(servos.azimuth_deg + AZIMUTH_STEP_DEG)


            avg_ldr = 0.5 * (raw_left + raw_right)
            if avg_ldr > 800: 
                servos.set_elevation(servos.elevation_deg + ELEVATION_STEP_DEG)
            elif avg_ldr < 200: 
                servos.set_elevation(servos.elevation_deg - ELEVATION_STEP_DEG)


            # --- Periodic Firestore write ---
            now = time.time()
            if now - last_send >= FIRESTORE_SEND_INTERVAL_SEC:
                if (VOLTAGE_MIN_OK <= v_in <= VOLTAGE_MAX_OK) and math.isfinite(v_in):
                    try:
                        firestore_send_voltage(db, v_in)
                        print(f"   -> Sent voltage={v_in:.3f} V  | "
                              f"L:{raw_left:4d} R:{raw_right:4d}  | "
                              f"Az:{servos.azimuth_deg:6.1f}° El:{servos.elevation_deg:6.1f}°  "
                              f"@ {time.strftime('%H:%M:%S')}")
                    except Exception as e:
                        print(f"   ❌ Firestore write failed: {e}")
                else:
                    print(f"   ⚠️ Skipping out-of-range voltage: {v_in:.3f} V")
                last_send = now

            elapsed = time.time() - loop_start
            sleep_time = CONTROL_PERIOD_SEC - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)

    except KeyboardInterrupt:
        print("\n🛑 Stopped by user.")
    finally:
        try:
            servos.stop()
        except Exception:
            pass
        try:
            adc.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
