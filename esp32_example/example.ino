/**
 * ESP32 音乐播放示例
 * 演示如何调用 music-server 一键下载音乐
 */

#include <WiFi.h>
#include "music_client.h"

// WiFi 配置
const char* ssid = "YOUR_WIFI_SSID";
const char* password = "YOUR_WIFI_PASSWORD";

// 音乐服务器地址
const char* musicServerUrl = "http://192.168.1.100:5200";

// 创建音乐客户端
MusicClient musicClient(musicServerUrl);

void setup() {
    Serial.begin(115200);
    
    // 连接 WiFi
    WiFi.begin(ssid, password);
    Serial.print("Connecting to WiFi");
    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
    }
    Serial.println("\nWiFi connected!");
    Serial.println("IP: " + WiFi.localIP().toString());
    
    // 检查音乐服务器状态
    if (musicClient.checkStatus()) {
        Serial.println("Music server is ready!");
    } else {
        Serial.println("Warning: Music server not logged in, some features may not work");
    }
    
    // 示例: 一键下载音乐
    downloadAndSaveMusic("周杰伦 稻香");
}

void loop() {
    // 可以在这里添加交互逻辑，如语音指令触发下载
    delay(1000);
}

/**
 * 一键下载音乐到服务器
 * 文件会自动保存为: /opt/xiaozhi-esp32-server/music/歌名-歌手.mp3
 */
void downloadAndSaveMusic(const String& keyword) {
    Serial.println("\n========================================");
    Serial.println("Downloading: " + keyword);
    Serial.println("========================================");
    
    String songName, artist, filePath;
    
    // 调用一键下载接口
    bool success = musicClient.downloadMusic(
        keyword,
        &songName,
        &artist,
        &filePath,
        "mp3"  // 格式: mp3, opus, wav
    );
    
    if (success) {
        Serial.println("========================================");
        Serial.println("Download Complete!");
        Serial.println("Song: " + songName);
        Serial.println("Artist: " + artist);
        Serial.println("Saved to: " + filePath);
        Serial.println("========================================");
        
        // TODO: 播放下载的文件
        // audioPlayer.play(filePath);
    } else {
        Serial.println("Download failed!");
    }
}

/**
 * 示例: 处理语音指令下载音乐
 */
void handleVoiceCommand(const String& command) {
    // 解析语音指令，如 "播放周杰伦的稻香"
    String keyword = command;
    keyword.replace("播放", "");
    keyword.replace("的", " ");
    keyword.trim();
    
    if (keyword.length() > 0) {
        downloadAndSaveMusic(keyword);
    }
}

