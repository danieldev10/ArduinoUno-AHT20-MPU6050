#include <Wire.h>
#include <AHT20.h>
// Note: the mpu6050 library is GONE on purpose — we read registers directly now.

#define MPU_ADDRESS 0x68

AHT20 aht20;

// Raw 16-bit values straight from the MPU's registers
int16_t rawAX, rawAY, rawAZ;   // accelerometer
int16_t rawTemp;               // MPU's own temperature
int16_t rawGX, rawGY, rawGZ;   // gyroscope

// Converted, human-readable values
float aX, aY, aZ;     // acceleration in g
float gX, gY, gZ;     // rotation in degrees/second
float mpuTemp;        // MPU temperature in C

// Reads two bytes from the MPU and combines them into one signed number.
// The high byte comes first, then the low byte.
int16_t read16()
{
  uint8_t hi = Wire.read();
  uint8_t lo = Wire.read();
  return (int16_t)((hi << 8) | lo);
}

void setup()
{
  Serial.begin(115200);
  Wire.begin();                 // start the I2C bus FIRST

  // Wake the MPU6050. It boots asleep, so write 0 to the power register (0x6B).
  Wire.beginTransmission(MPU_ADDRESS);
  Wire.write(0x6B);             // PWR_MGMT_1 register
  Wire.write(0x00);             // 0 = wake up
  Wire.endTransmission();

  // Set gyro range to +-250 deg/s (most sensitive) -> divide raw by 131.
  Wire.beginTransmission(MPU_ADDRESS);
  Wire.write(0x1B);             // GYRO_CONFIG register
  Wire.write(0x00);
  Wire.endTransmission();

  // Set accel range to +-2g (most sensitive) -> divide raw by 16384.
  Wire.beginTransmission(MPU_ADDRESS);
  Wire.write(0x1C);             // ACCEL_CONFIG register
  Wire.write(0x00);
  Wire.endTransmission();

  if (aht20.begin() == false)
  {
    Serial.println("AHT20 not detected. Please check wiring. Freezing.");
    while (true);
  }
}

void readMPU()
{
  // Point at the first data register, then read 14 bytes in one burst.
  // They always arrive in this fixed order (2 bytes each):
  //   accelX, accelY, accelZ, temp, gyroX, gyroY, gyroZ
  Wire.beginTransmission(MPU_ADDRESS);
  Wire.write(0x3B);                  // ACCEL_XOUT_H = first data register
  Wire.endTransmission(false);       // 'false' keeps the line open for reading
  Wire.requestFrom(MPU_ADDRESS, 14); // grab all 14 data bytes

  rawAX   = read16();
  rawAY   = read16();
  rawAZ   = read16();
  rawTemp = read16();
  rawGX   = read16();
  rawGY   = read16();
  rawGZ   = read16();

  // Turn raw counts into real units using the MPU6050's scale factors.
  aX = rawAX / 16384.0;   // g
  aY = rawAY / 16384.0;
  aZ = rawAZ / 16384.0;

  gX = rawGX / 131.0;     // degrees per second
  gY = rawGY / 131.0;
  gZ = rawGZ / 131.0;

  mpuTemp = rawTemp / 340.0 + 36.53;   // degrees C
}

void loop()
{
  float temperature = aht20.getTemperature();
  float humidity = aht20.getHumidity();

  readMPU();   // fills gX/gY/gZ, aX/aY/aZ, mpuTemp directly from registers

  // One comma-separated line, same 9-value order as before:
  // temperature, humidity, gX, gY, gZ, aX, aY, aZ, mpuTemp
  Serial.print(temperature, 2); Serial.print(",");
  Serial.print(humidity, 2);    Serial.print(",");
  Serial.print(gX, 4);          Serial.print(",");   // 4 decimals — your idea!
  Serial.print(gY, 4);          Serial.print(",");
  Serial.print(gZ, 4);          Serial.print(",");
  Serial.print(aX, 4);          Serial.print(",");
  Serial.print(aY, 4);          Serial.print(",");
  Serial.print(aZ, 4);          Serial.print(",");
  Serial.println(mpuTemp, 2);   // println on the LAST one ends the line

  delay(500);
}