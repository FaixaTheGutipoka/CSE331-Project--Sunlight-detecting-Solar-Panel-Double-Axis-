#include <Servo.h>

#define LDR1X A0
#define LDR2X A1
#define LDR1Y A2
#define LDR2Y A3
#define error 10
const int debugMode = 0;
const int voltageSensorPin = A5;
float vIn;
float vOut;
float voltageSensorVal;
const float factor = 5.128;
const float vCC = 5.00;
int servoX_angle = 90;
int servoY_angle = 90;
Servo servoX;
Servo servoY;

void setup() {
  Serial.begin(9600);
  servoX.attach(11);
  servoX.write(servoX_angle);
  servoY.attach(10);
  servoY.write(servoX_angle);
  delay(1000);
}

void loop() {

  voltageSensorVal = analogRead(voltageSensorPin);
  vOut = (voltageSensorVal / 1024) * vCC;
  vIn = vOut * factor;

  // Serial.print("Voltage = ");
  if (debugMode == 0) {
    Serial.println(vIn);
  }
  //  Serial.println("V");
  //Serial.println("This shit works!!!!");

  int ldr1x = analogRead(LDR1X);
  int ldr2x = analogRead(LDR2X);
  int ldr1y = analogRead(LDR1Y);
  int ldr2y = analogRead(LDR2Y);

  //Serial.println(ldr1x);
  //Serial.println(ldr2x);

  int value1x = abs(ldr1x - ldr2x);
  int value2x = abs(ldr2x - ldr1x);

  if (!((value1x <= error) || (value2x <= error))) {
    if (ldr1x > ldr2x) {
      if (servoX_angle > 0) {
        servoX_angle -= 1;
      }
    }
    if (ldr1x < ldr2x) {
      if (servoX_angle < 180) {
        servoX_angle += 1;
      }
    }
  }

  //Serial.println(ldr1y);
  //Serial.println(ldr2y);

  int value1y = abs(ldr1y - ldr2y);
  int value2y = abs(ldr2y - ldr1y);

  if (!((value1y <= error) || (value2y <= error))) {
    if (ldr1y > ldr2y) {
      if (servoY_angle > 0) {
        servoY_angle -= 1;
      }
    }
    if (ldr1y < ldr2y) {
      if (servoY_angle < 180) {
        servoY_angle += 1;
      }
    }
  }

  // Debug
  if (debugMode == 1) {
    char debug[60];
    char voltText[6];
    dtostrf(vIn, 2, 2, voltText);
    sprintf(debug, "V: %s | 1X: %d | 2X: %d  | 1Y: %d | 2Y: %d | S: %d\n", voltText, ldr1x, ldr2x, ldr1y, ldr2y, servoX_angle);
    Serial.write(debug);
  }

  servoX.write(servoX_angle);
  servoY.write(servoY_angle);
  delay(28);
}