import Foundation
import Testing
@testable import AlterEgoCore

private let ayarSatiri = """
{"tur":"model_ayar","istek":"m1","secim":{"saglayici":"openrouter","model":"a/iyi","saklamasin":true,"yedek":false,"goruntu":true,\
"baglam":1048576,"bulut":true,"ekran":true,"baslik":"OpenRouter","adres":"","ozet":"OpenRouter · a/iyi seçili"},\
"saglayicilar":[{"ad":"yerel","baslik":"Bu Mac (Qwen4)","anahtar_gerek":false,"adres_gerek":false,"anahtar_var":false,"oneri":"q","not":""},\
{"ad":"openrouter","baslik":"OpenRouter","anahtar_gerek":true,"adres_gerek":false,"anahtar_var":true,"oneri":"a/iyi","not":"n"}]}
"""

private func model(_ id: String, tools: Bool? = true, image: Bool? = true, noRetention: Bool? = true) -> ModelInfo {
    ModelInfo(id: id, name: id, tools: tools, image: image, context: 200_000, price: [0.15, 0.6], noRetention: noRetention)
}

@Suite("Model ayarı protokolü")
struct ModelCodecTests {
    @Test("Ayar çözülür")
    func decodesSettings() throws {
        guard case .event(.modelAyar(let istek, let ayar)) = StdioDecoder.decode(lineData: Data(ayarSatiri.utf8)) else {
            Issue.record("model_ayar çözülemedi"); return
        }
        #expect(istek == "m1")
        #expect(ayar.selection.provider == "openrouter" && ayar.selection.model == "a/iyi" && !ayar.selection.fallback)
        #expect(ayar.providers.map(\.id) == ["yerel", "openrouter"])
        #expect(ayar.providers[1].hasKey && ayar.providers[1].needsKey && ayar.providers[1].suggestion == "a/iyi")
    }

    @Test("Liste çözülür; bilinmeyen yetenek boş kalır")
    func decodesList() throws {
        let line = """
        {"tur":"model_listesi","istek":"l","saglayici":"deepseek","modeller":[\
        {"id":"x","ad":"X","arac":true,"goruntu":null,"baglam":1000000,"fiyat":[0.15,0.6],"saklamasiz":null},{"ad":"kimliksiz"}]}
        """
        guard case .event(.modelListesi(_, let saglayici, let liste)) = StdioDecoder.decode(lineData: Data(line.utf8)) else {
            Issue.record("model_listesi çözülemedi"); return
        }
        #expect(saglayici == "deepseek")
        #expect(liste == [ModelInfo(id: "x", name: "X", tools: true, image: nil, context: 1_000_000, price: [0.15, 0.6], noRetention: nil)])
    }

    @Test("Hatanın nedeni taşınır")
    func decodesReason() {
        let line = Data(#"{"tur":"hata","istek":"s","kod":"model_secilemedi","neden":"Kredi bitti."}"#.utf8)
        #expect(StdioDecoder.decode(lineData: line) == .event(.hata(istek: "s", kod: "model_secilemedi", neden: "Kredi bitti.")))
    }

    @Test("Seçme satırı; anahtar yalnız girildiyse gider")
    func encodesChoice() throws {
        func satir(_ key: String?) throws -> [String: Any] {
            let c = ClientCommand.modelSec(istek: "s", secim: ModelChoice(provider: "ozel", model: "m", address: "https://a.example/v1",
                                                                         noRetention: true, fallback: false, key: key))
            return try #require(JSONSerialization.jsonObject(with: c.encodedLine()) as? [String: Any])
        }
        let o = try satir("gizli")
        #expect(o["tur"] as? String == "model_sec" && o["saglayici"] as? String == "ozel" && o["adres"] as? String == "https://a.example/v1")
        #expect(o["saklamasin"] as? Bool == true && o["yedek"] as? Bool == false && o["anahtar"] as? String == "gizli")
        #expect(try satir(nil)["anahtar"] == nil)
    }

    @Test("Anahtar yanlışlıkla yazdırılamaz")
    func keyNeverDescribed() {
        let c = ModelChoice(provider: "openrouter", model: "m", address: "", noRetention: true, fallback: true, key: "sk-gizli-anahtar")
        #expect(!String(describing: c).contains("gizli") && !String(reflecting: c).contains("gizli"))
        #expect(!String(describing: ClientCommand.modelSec(istek: "s", secim: c)).contains("gizli"))
    }

    @Test("Durum: bulutta sağlayıcı ve bağlantı")
    func decodesCloudStatus() {
        let line = Data(#"{"tur":"sistem_durumu","istek":"d","omlx":false,"bulut":true,"saglayici":"OpenRouter","baglanti":"kredi","model":"deepseek/v4"}"#.utf8)
        guard case .event(.sistemDurumu(_, let s)) = StdioDecoder.decode(lineData: line) else { Issue.record("durum çözülemedi"); return }
        #expect(s.cloud && s.link == .noCredit && s.model == "deepseek/v4")
        #expect(s.modelLabel == "Kredi bitti" && !s.modelOK)
    }

    @Test("Durum satırı metni", arguments: [("hazir", "v4", true), ("anahtar", "Anahtar geçersiz", false), ("internet", "İnternet yok", false), ("kapali", "Sunucu kapalı", false)])
    func statusLabels(link: String, label: String, ok: Bool) {
        let s = SystemHealthStatus(omlx: false, model: "deepseek/v4", freefall: true, ocr: true, whisper: true, google: .kapali,
                                   cloud: true, link: ModelLink(rawValue: link)!)
        #expect(s.modelLabel == label && s.modelOK == ok)
    }
}

@Suite("Model listesi süzgeci")
struct ModelFilterTests {
    let hepsi = [model("b/saklayan", noRetention: false), model("c/aracsiz", tools: false), model("deepseek/flash"), model("a/ucuz"), model("d/belirsiz", tools: nil, noRetention: nil)]

    @Test("Seçilemeyenler gizlenir, önerilen başta")
    func hidesUnselectable() {
        #expect(ModelInfo.filter(hepsi, query: "", noRetention: true, suggestion: "deepseek/flash").map(\.id) == ["deepseek/flash", "a/ucuz", "d/belirsiz"])
        #expect(ModelInfo.filter(hepsi, query: "", noRetention: false, suggestion: "").map(\.id) == ["b/saklayan", "deepseek/flash", "a/ucuz", "d/belirsiz"])
    }

    @Test("Arama sözcük sırasına bakmaz")
    func search() {
        #expect(ModelInfo.filter(hepsi, query: "FLASH deep", noRetention: true, suggestion: "").map(\.id) == ["deepseek/flash"])
        #expect(ModelInfo.filter(hepsi, query: "yok", noRetention: true, suggestion: "").isEmpty)
    }

    @Test("Özet satırı")
    func detail() {
        #expect(model("x").detail == "görüntü okur · 200K bağlam · 1M token: $0.15 giriş, $0.60 çıkış")
        #expect(ModelInfo(id: "x", name: "x", tools: nil, image: false, context: nil, price: nil, noRetention: nil).detail == "yalnız metin")
    }
}

@Suite("Model seçimi")
struct ModelStoreTests {
    @MainActor private func store() async -> (SessionStore, MockStdioTransport) {
        let mock = MockStdioTransport()
        let store = SessionStore { mock }
        await store.connect()
        await mock.emit(.event(.gecmis(istek: "init-1", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })
        return (store, mock)
    }

    @MainActor private func waitUntil(_ c: @MainActor () -> Bool) async -> Bool {
        for _ in 0..<200 {
            if c() { return true }
            try? await Task.sleep(for: .milliseconds(10))
        }
        return c()
    }

    private func bulut(_ link: ModelLink = .ready) -> ServerEvent {
        .sistemDurumu(istek: "d", status: SystemHealthStatus(omlx: false, model: "a/iyi", freefall: true, ocr: true, whisper: true,
                                                             google: .kapali, cloud: true, link: link))
    }

    private let secim = ModelSelection(provider: "openrouter", title: "OpenRouter", model: "a/iyi", address: "", noRetention: true,
                                       fallback: true, cloud: true, drivesScreen: true, summary: "OpenRouter · a/iyi seçili")

    @Test("Bulut seçiliyken Qwen4 kapalı olsa da mesaj gönderilir")
    @MainActor func cloudIsReady() async {
        let (store, mock) = await store()
        await mock.emit(.event(.sistemDurumu(istek: "d", status: SystemHealthStatus(
            omlx: false, model: "Qwen4", freefall: true, ocr: true, whisper: true, google: .kapali))))
        #expect(await waitUntil { store.modelState == .kapali })
        await mock.emit(.event(bulut()))
        #expect(await waitUntil { store.modelState == .hazir })
        #expect(store.canSendMessage)
    }

    @Test("Seçim: denenirken meşgul, sonra özet ve durum yenileme")
    @MainActor func chooseModel() async {
        let (store, mock) = await store()
        await store.chooseModel(ModelChoice(provider: "openrouter", model: "a/iyi", address: "", noRetention: true, fallback: true, key: "k"))
        #expect(store.isChoosingModel)
        guard case .modelSec(let istek, _) = await mock.recordedCommands().last else { Issue.record("model_sec gitmedi"); return }
        await store.chooseModel(ModelChoice(provider: "deepseek", model: "x", address: "", noRetention: true, fallback: true, key: nil))
        #expect(await mock.recordedCommands().filter { $0.typeLabel == "model_sec" }.count == 1)
        await mock.emit(.event(.modelSecildi(istek: istek, secim: secim)))
        #expect(await waitUntil { !store.isChoosingModel && store.modelFeedback?.isError == false })
        #expect(store.modelFeedback?.text == "OpenRouter · a/iyi seçili")
        var turler: [String] = []
        for _ in 0..<100 where !(turler.contains("sistem_durumu") && turler.contains("model_ayar")) {
            try? await Task.sleep(for: .milliseconds(10))
            turler = await mock.recordedCommands().map(\.typeLabel)
        }
        #expect(turler.suffix(3).contains("sistem_durumu") && turler.contains("model_ayar"))
    }

    @Test("Seçilemezse neden sayfada görünür")
    @MainActor func chooseFails() async {
        let (store, mock) = await store()
        await store.chooseModel(ModelChoice(provider: "openrouter", model: "a", address: "", noRetention: true, fallback: true, key: nil))
        guard case .modelSec(let istek, _) = await mock.recordedCommands().last else { Issue.record("model_sec gitmedi"); return }
        await mock.emit(.event(.hata(istek: istek, kod: "model_secilemedi", neden: "OpenRouter kredin bitti.")))
        #expect(await waitUntil { store.modelFeedback == ModelFeedback(text: "OpenRouter kredin bitti.", isError: true) })
        #expect(!store.isChoosingModel && store.statusNotice == nil)
    }

    @Test("Görev sürerken seçim gönderilmez")
    @MainActor func busyRefusesChoice() async {
        let (store, mock) = await store()
        _ = await store.sendMessage("görev")
        await store.chooseModel(ModelChoice(provider: "openrouter", model: "a", address: "", noRetention: true, fallback: true, key: nil))
        #expect(await !mock.recordedCommands().contains { $0.typeLabel == "model_sec" })
        #expect(!store.isChoosingModel)
    }

    @Test("Geç gelen eski sağlayıcı listesi yok sayılır")
    @MainActor func staleListIgnored() async {
        let (store, mock) = await store()
        await store.loadModels(provider: "openrouter")
        guard case .modelListesi(let eski, _) = await mock.recordedCommands().last else { Issue.record("liste istenmedi"); return }
        await store.loadModels(provider: "deepseek")
        guard case .modelListesi(let yeni, _) = await mock.recordedCommands().last else { Issue.record("liste istenmedi"); return }
        await mock.emit(.event(.modelListesi(istek: yeni, saglayici: "deepseek", modeller: [model("deepseek-flash")])))
        await mock.emit(.event(.modelListesi(istek: eski, saglayici: "openrouter", modeller: [model("a"), model("b")])))
        try? await Task.sleep(for: .milliseconds(60))
        #expect(store.modelList.map(\.id) == ["deepseek-flash"] && !store.isLoadingModels)
    }

    @Test("Liste, henüz kaydedilmemiş anahtarla istenir; anahtar açıklamaya düşmez")
    @MainActor func listUsesTypedKey() async throws {
        let (store, mock) = await store()
        await store.loadModels(provider: "gemini", key: "gizli-anahtar")
        let c = try #require(await mock.recordedCommands().last)
        let o = try #require(JSONSerialization.jsonObject(with: c.encodedLine()) as? [String: Any])
        #expect(o["tur"] as? String == "model_listesi" && o["saglayici"] as? String == "gemini" && o["anahtar"] as? String == "gizli-anahtar")
        #expect(!String(describing: c).contains("gizli") && !String(reflecting: c).contains("gizli"))
        await store.loadModels(provider: "gemini")
        let c2 = try #require(await mock.recordedCommands().last)
        let o2 = try #require(JSONSerialization.jsonObject(with: c2.encodedLine()) as? [String: Any])
        #expect(o2["anahtar"] == nil)
    }

    @Test("Qwen4 açılırken görev bunu söyler, sonraki olayda kalkar")
    @MainActor func startingLocalModelIsShown() async {
        let (store, mock) = await store()
        _ = await store.sendMessage("görev")
        guard let istek = await mock.recordedCommands().last?.requestID else { Issue.record("görev başlamadı"); return }
        await mock.emit(.event(.basladi(istek: istek)))
        await mock.emit(.event(.durum(istek: istek, olay: "yedek_aciliyor", adim: nil, profil: nil, ekranSonucu: nil)))
        #expect(await waitUntil { store.turns.last?.activity == "Qwen4 başlatılıyor…" })
        await mock.emit(.event(.durum(istek: istek, olay: "yedek", adim: nil, profil: nil, ekranSonucu: nil)))
        #expect(await waitUntil { store.turns.last?.activity == nil })
    }

    @Test("Verinin dışarı çıktığı seçimler", arguments: [
        ("openrouter", "a/b", true), ("ozel", "m", true), ("yerel", "", false), ("lmstudio", "m", false), ("ollama", "qwen:7b", false),
        ("ollama", "gpt-oss:120b-cloud", true)])
    func sendsData(provider: String, model: String, beklenen: Bool) {
        #expect(ModelSelection.sendsData(provider: provider, model: model) == beklenen)
    }

    @Test("Bağlantı koparsa deneme bekler durumda kalmaz")
    @MainActor func disconnectClears() async {
        let (store, mock) = await store()
        await store.chooseModel(ModelChoice(provider: "openrouter", model: "a", address: "", noRetention: true, fallback: true, key: nil))
        await mock.finishStream(exitCode: 1)
        #expect(await waitUntil { !store.isChoosingModel })
    }
}
