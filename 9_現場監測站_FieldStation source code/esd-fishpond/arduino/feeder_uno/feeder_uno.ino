// ===========================================================================
// 檔案 File：feeder_uno.ino
// 中文：Arduino 投餵器控制器：收到 FEED n 以硬體 PWM 轉動 SG90，轉完回報 DONE n
// English: Arduino feeder controller: on FEED n drives the SG90 with hardware PWM and replies DONE n
// 執行／位置 Usage：Arduino IDE 燒錄到 UNO
// ===========================================================================
/*
 * feeder_uno.ino — 魚池監測站「投餵器控制器」（Arduino UNO）
 *
 * 分工：樹莓派負責判斷（估測可信才投餵、算出轉幾次），Arduino 負責即時控制伺服馬達。
 *   - 硬體計時 PWM（Servo 函式庫，Timer1）：脈衝穩定，馬達不會像 Linux 軟體 PWM 那樣顫動
 *   - 轉完回報 DONE：樹莓派收到才記為「已確認投餵」，沒回報就記失敗
 *   - 故障安全：只有收到完整、合法的指令才轉；不完整的指令 1 秒後丟棄；閒置時放開馬達
 *
 * 通訊協定（9600 bps，每行一個指令，以換行結尾）：
 *   樹莓派 → Arduino      Arduino → 樹莓派
 *   FEED n（n = 1~20）    ACK n  （收到，開始轉）… DONE n（轉完）
 *   PING                  PONG   （連線測試）
 *   其他                  ERR ...（格式錯誤，不轉）
 *
 * 接線：
 *   D9  → SG90 黃線（訊號）；SG90 橘線 → 5V、棕線 → GND
 *   D10 (RX) ← 樹莓派 GPIO14 TXD（實體第 8 腳）
 *   D11 (TX) → 分壓（150Ω 串到樹莓派，再兩顆 150Ω 串聯接 GND）→ 樹莓派 GPIO15 RXD（實體第 10 腳）
 *   GND      → 樹莓派 GND（共地）
 *   USB      → 手機充電器或電腦（供電；接電腦時可用「序列埠監控視窗」直接打 FEED 2 測試）
 *
 * 與樹莓派通訊用 SoftwareSerial（D10/D11），D0/D1 留給 USB，上傳程式時不必拔線。
 */
#include <Servo.h>
#include <SoftwareSerial.h>

const byte SERVO_PIN = 9;
const byte PI_RX = 10;              // 接樹莓派 TXD
const byte PI_TX = 11;              // 經分壓接樹莓派 RXD
const int TURN_MS = 600;            // 每次轉到定位的等待時間（與樹莓派直接控制時相同）
const int MAX_TURNS = 20;
const unsigned long LINE_TIMEOUT_MS = 1000;   // 指令沒收完整就丟棄

SoftwareSerial pi(PI_RX, PI_TX);
Servo servo;

struct LineBuffer {
  char buf[33];
  byte len = 0;
  unsigned long lastByte = 0;
};
LineBuffer fromPi, fromUsb;

void reply(const String &msg) {
  pi.println(msg);                  // 回給樹莓派
  Serial.println(msg);              // 同時印到 USB 序列埠監控視窗（除錯用）
}

void feed(int turns) {
  servo.attach(SERVO_PIN);
  servo.write(0);
  delay(TURN_MS);
  for (int i = 0; i < turns; i++) {
    digitalWrite(LED_BUILTIN, HIGH);
    servo.write(180);               // 葉片轉過去：撥出一份飼料
    delay(TURN_MS);
    servo.write(0);                 // 轉回原位
    delay(TURN_MS);
    digitalWrite(LED_BUILTIN, LOW);
  }
  servo.detach();                   // 停止送脈衝，閒置時馬達不抖動
}

void handle(char *line) {
  String cmd = String(line);
  cmd.trim();
  if (cmd.length() == 0) return;
  if (cmd == "PING") {
    reply("PONG");
    return;
  }
  if (cmd.startsWith("FEED ")) {
    String arg = cmd.substring(5);
    arg.trim();
    int n = arg.toInt();
    if (arg.length() == 0 || n < 1 || n > MAX_TURNS || String(n) != arg) {
      reply("ERR turns must be 1-20");
      return;
    }
    reply("ACK " + String(n));
    feed(n);
    reply("DONE " + String(n));
    return;
  }
  reply("ERR unknown command");
}

void readLine(Stream &port, LineBuffer &lb) {
  while (port.available()) {
    char c = port.read();
    lb.lastByte = millis();
    if (c == '\n') {
      lb.buf[lb.len] = '\0';
      handle(lb.buf);
      lb.len = 0;
    } else if (c != '\r') {
      if (lb.len < sizeof(lb.buf) - 1) lb.buf[lb.len++] = c;
      else lb.len = 0;              // 太長視為雜訊，整行丟棄
    }
  }
  if (lb.len > 0 && millis() - lb.lastByte > LINE_TIMEOUT_MS) lb.len = 0;   // 不完整的指令不執行
}

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(9600);
  pi.begin(9600);
  Serial.println(F("feeder ready: FEED n / PING"));
}

void loop() {
  readLine(pi, fromPi);
  readLine(Serial, fromUsb);
}
