// Nod screen test: checks the Waveshare 1.47in screen on its own, without the Nod firmware.
// Same pins as the Nod key. Runs the screen bus slowly (1 MHz), so long or bent wires still work.
// Upload it, then open Tools > Serial Monitor at 115200 to follow along.
//
// What you should see: the screen cycles RED, GREEN, BLUE, WHITE, then a test card with big text,
// two seconds each, over and over. The Serial Monitor prints each step.

#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_ST7789.h>

const uint8_t TFT_CS = 1, TFT_DC = 2, TFT_RST = 3, TFT_BL = 6;   // D1, D2, D3, D6 (CLK = D8, DIN = D10)
const int16_t SW = 172, SH = 320;

Adafruit_ST7789 tft(TFT_CS, TFT_DC, TFT_RST);

void step(const char *name, uint16_t color) {
  Serial.print("screen: ");
  Serial.println(name);
  tft.fillScreen(color);
  delay(2000);
}

void setup() {
  Serial.begin(115200);
  delay(1500);                       // time to open the Serial Monitor
  Serial.println("Nod screen test starting");

  pinMode(TFT_BL, OUTPUT);
  digitalWrite(TFT_BL, HIGH);        // backlight fully on

  tft.init(SW, SH);
  tft.setSPISpeed(1000000);          // 1 MHz instead of the firmware's 32 MHz
  tft.setRotation(0);
  Serial.println("screen started");
}

void loop() {
  step("RED", ST77XX_RED);
  step("GREEN", ST77XX_GREEN);
  step("BLUE", ST77XX_BLUE);
  step("WHITE", ST77XX_WHITE);

  Serial.println("screen: test card");
  tft.fillScreen(ST77XX_BLACK);
  tft.setTextColor(ST77XX_WHITE);
  tft.setTextSize(4);
  tft.setCursor(30, 120);
  tft.print("NOD");
  tft.setTextSize(2);
  tft.setCursor(20, 180);
  tft.print("screen ok");
  tft.drawRect(0, 0, SW, SH, ST77XX_RED);
  delay(3000);
}
