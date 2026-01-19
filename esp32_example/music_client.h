/**
 * ESP32 音乐服务客户端
 * 用于调用 music-server API
 */

#ifndef MUSIC_CLIENT_H
#define MUSIC_CLIENT_H

#include <Arduino.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>

class MusicClient {
public:
    /**
     * 构造函数
     * @param serverUrl 音乐服务器地址，如 "http://192.168.1.100:5200"
     */
    MusicClient(const String& serverUrl) : _serverUrl(serverUrl) {}

    /**
     * 一键下载音乐到服务器 music 文件夹
     * 自动选择最佳平台，文件名格式: 歌名-歌手.mp3
     * 
     * @param keyword 搜索关键词（歌名/歌手）
     * @param songName 输出: 歌曲名
     * @param artist 输出: 歌手名
     * @param filePath 输出: 保存的文件路径
     * @param format 音频格式: "mp3", "opus", "wav"
     * @return true 成功
     */
    bool downloadMusic(const String& keyword, 
                       String* songName = nullptr, 
                       String* artist = nullptr,
                       String* filePath = nullptr,
                       const String& format = "mp3") {
        HTTPClient http;
        String url = _serverUrl + "/api/esp32/download?keyword=" + urlEncode(keyword) 
                   + "&format=" + format;
        
        http.begin(url);
        http.setTimeout(120000);  // 120秒超时（下载转码需要时间）
        
        int httpCode = http.GET();
        bool success = false;
        
        if (httpCode == HTTP_CODE_OK) {
            String payload = http.getString();
            
            JsonDocument doc;
            DeserializationError error = deserializeJson(doc, payload);
            
            if (!error && doc["code"] == 200) {
                JsonObject data = doc["data"];
                
                if (songName) *songName = data["song_name"].as<String>();
                if (artist) *artist = data["artist"].as<String>();
                if (filePath) *filePath = data["path"].as<String>();
                
                success = true;
                
                Serial.printf("[Music] Downloaded: %s - %s (%s)\n", 
                    data["song_name"].as<const char*>(),
                    data["artist"].as<const char*>(),
                    data["platform"].as<const char*>());
                Serial.printf("[Music] File: %s (%.2f MB)\n",
                    data["filename"].as<const char*>(),
                    data["size_mb"].as<float>());
            } else {
                Serial.printf("[Music] Error: %s\n", doc["message"].as<const char*>());
            }
        } else {
            Serial.printf("[Music] HTTP Error: %d\n", httpCode);
        }
        
        http.end();
        return success;
    }

    /**
     * 搜索并获取第一首歌曲的播放链接（不下载）
     * @param keyword 搜索关键词
     * @param platform 平台: "qq" 或 "netease"
     * @param songName 输出: 歌曲名称
     * @param artist 输出: 歌手
     * @return 播放URL，失败返回空字符串
     */
    String searchAndPlay(const String& keyword, const String& platform = "qq", 
                         String* songName = nullptr, String* artist = nullptr) {
        HTTPClient http;
        String url = _serverUrl + "/api/music/play?keyword=" + urlEncode(keyword) + "&platform=" + platform;
        
        http.begin(url);
        http.setTimeout(15000);  // 15秒超时
        
        int httpCode = http.GET();
        String result = "";
        
        if (httpCode == HTTP_CODE_OK) {
            String payload = http.getString();
            
            JsonDocument doc;
            DeserializationError error = deserializeJson(doc, payload);
            
            if (!error && doc["code"] == 200) {
                JsonObject data = doc["data"];
                result = data["url"].as<String>();
                
                if (songName) *songName = data["song"]["name"].as<String>();
                if (artist) *artist = data["song"]["artist"].as<String>();
            }
        }
        
        http.end();
        return result;
    }

    /**
     * 仅搜索歌曲（不获取URL）
     * @param keyword 搜索关键词
     * @param platform 平台
     * @param limit 返回数量
     * @return JSON 格式的搜索结果
     */
    String search(const String& keyword, const String& platform = "qq", int limit = 5) {
        HTTPClient http;
        String url = _serverUrl + "/api/music/search?keyword=" + urlEncode(keyword) 
                   + "&platform=" + platform + "&limit=" + String(limit);
        
        http.begin(url);
        http.setTimeout(10000);
        
        int httpCode = http.GET();
        String result = "";
        
        if (httpCode == HTTP_CODE_OK) {
            result = http.getString();
        }
        
        http.end();
        return result;
    }

    /**
     * 根据歌曲ID获取播放链接
     * @param songId 歌曲ID
     * @param platform 平台
     * @return 播放URL
     */
    String getUrl(const String& songId, const String& platform = "qq") {
        HTTPClient http;
        String url = _serverUrl + "/api/music/url?song_id=" + songId + "&platform=" + platform;
        
        http.begin(url);
        http.setTimeout(10000);
        
        int httpCode = http.GET();
        String result = "";
        
        if (httpCode == HTTP_CODE_OK) {
            String payload = http.getString();
            
            JsonDocument doc;
            DeserializationError error = deserializeJson(doc, payload);
            
            if (!error && doc["code"] == 200) {
                result = doc["data"]["url"].as<String>();
            }
        }
        
        http.end();
        return result;
    }

    /**
     * 检查服务器登录状态
     * @return true 如果至少一个平台已登录
     */
    bool checkStatus() {
        HTTPClient http;
        String url = _serverUrl + "/api/status";
        
        http.begin(url);
        http.setTimeout(5000);
        
        int httpCode = http.GET();
        bool result = false;
        
        if (httpCode == HTTP_CODE_OK) {
            String payload = http.getString();
            
            JsonDocument doc;
            DeserializationError error = deserializeJson(doc, payload);
            
            if (!error && doc["code"] == 200) {
                JsonObject data = doc["data"];
                result = data["qq"]["logged_in"].as<bool>() || 
                         data["netease"]["logged_in"].as<bool>();
            }
        }
        
        http.end();
        return result;
    }

private:
    String _serverUrl;

    String urlEncode(const String& str) {
        String encoded = "";
        char c;
        char code0, code1;
        for (size_t i = 0; i < str.length(); i++) {
            c = str.charAt(i);
            if (isalnum(c)) {
                encoded += c;
            } else if (c == ' ') {
                encoded += '+';
            } else {
                code0 = (c >> 4) & 0xF;
                code1 = c & 0xF;
                encoded += '%';
                encoded += "0123456789ABCDEF"[code0];
                encoded += "0123456789ABCDEF"[code1];
            }
        }
        return encoded;
    }
};

#endif // MUSIC_CLIENT_H
