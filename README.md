# 🌞 Raspberry Pi 5 Solar Tracker + Firestore Logger

This project runs **entirely on a Raspberry Pi 5** (no Arduino required).  
It tracks the sun using two **LDRs** and **two servos**, measures the solar panel voltage via an **MCP3008 ADC**, and logs the voltage to **Google Firestore**.

---

## 🔧 Hardware Used
- Raspberry Pi 5 (any Linux-capable Pi works)
- MCP3008 (10-bit SPI ADC)
- 2x LDRs (light sensors, in voltage dividers)
- 2x Servos (azimuth + elevation control)
- Solar panel + resistor divider for voltage measurement
- Separate 5 V servo power supply (common GND with Pi)
- Jumper wires, breadboard, resistors (for dividers)

---

## 📡 Protocols & Interfaces
- **SPI** → MCP3008 ADC for analog reads (voltage + LDRs)  
- **PWM (pigpio)** → Servo control (hardware PWM)  
- **I²C / UART** → *Not used in this build*  
- **Firestore (gRPC/HTTPS)** → Cloud logging with Firebase Admin SDK  

---

## 🪛 Wiring

### MCP3008 (SPI0 CE0)
| MCP3008 Pin | Connects to (Pi 5) |
|-------------|---------------------|
| VDD, VREF   | 3.3 V |
| AGND, DGND  | GND |
| CLK         | GPIO11 (SCLK) |
| DOUT        | GPIO9 (MISO) |
| DIN         | GPIO10 (MOSI) |
| CS/SHDN     | GPIO8 (CE0) |

- **CH0** = Panel voltage divider  
- **CH1** = LDR (left)  
- **CH2** = LDR (right)  

### Servos
- **Azimuth servo**: GPIO12 (PWM0)  
- **Elevation servo**: GPIO13 (PWM1)  
- Servo VCC = 5 V (external supply recommended), GND shared with Pi.

### Voltage Divider (panel → MCP3008 CH0)
Use resistors sized for your panel max voltage.  
`V_in = V_out × DIVIDER_FACTOR`  
Set `DIVIDER_FACTOR` in the code accordingly.

---

## 💻 Software Setup

### 1. Enable required protocols
```bash
sudo raspi-config
# Interface Options → SPI → Enable
