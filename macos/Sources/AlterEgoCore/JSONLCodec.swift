import Foundation

public enum FramedLine: Sendable, Equatable {
    case line(Data)
    case oversized(byteCount: Int)
}

public struct JSONLLineBuffer: Sendable {
    public let maxLineBytes: Int
    private var buffer = Data()
    private var discarding = false
    private var discardedCount = 0

    public init(maxLineBytes: Int = 1_048_576) {
        self.maxLineBytes = maxLineBytes
    }

    public mutating func append(_ chunk: Data) -> [FramedLine] {
        var results: [FramedLine] = []
        var cursor = chunk.startIndex

        while cursor < chunk.endIndex {
            if discarding {
                if let nl = chunk[cursor...].firstIndex(of: 0x0A) {
                    discardedCount += chunk.distance(from: cursor, to: nl)
                    results.append(.oversized(byteCount: discardedCount))
                    discarding = false
                    discardedCount = 0
                    cursor = chunk.index(after: nl)
                } else {
                    discardedCount += chunk.distance(from: cursor, to: chunk.endIndex)
                    break
                }
                continue
            }

            if let nl = chunk[cursor...].firstIndex(of: 0x0A) {
                let sliceLen = chunk.distance(from: cursor, to: nl)
                if buffer.count + sliceLen > maxLineBytes {
                    let total = buffer.count + sliceLen
                    buffer.removeAll(keepingCapacity: true)
                    results.append(.oversized(byteCount: total))
                } else {
                    buffer.append(chunk[cursor..<nl])
                    if buffer.last == 0x0D {
                        buffer.removeLast()
                    }
                    if !buffer.isEmpty {
                        results.append(.line(buffer))
                    }
                    buffer.removeAll(keepingCapacity: true)
                }
                cursor = chunk.index(after: nl)
            } else {
                let remaining = chunk.distance(from: cursor, to: chunk.endIndex)
                if buffer.count + remaining > maxLineBytes {
                    discardedCount = buffer.count + remaining
                    buffer.removeAll(keepingCapacity: true)
                    discarding = true
                } else {
                    buffer.append(chunk[cursor..<chunk.endIndex])
                }
                break
            }
        }
        return results
    }

    public mutating func flushPending() -> [FramedLine] {
        if discarding {
            let count = discardedCount
            discarding = false
            discardedCount = 0
            return [.oversized(byteCount: count)]
        }
        guard !buffer.isEmpty else { return [] }
        if buffer.last == 0x0D {
            buffer.removeLast()
        }
        let line = buffer
        buffer.removeAll(keepingCapacity: false)
        return line.isEmpty ? [] : [.line(line)]
    }
}

public enum DecodeResult: Sendable, Equatable {
    case event(ServerEvent)
    case rejectedMissingRequestID(tur: String?)
    case rejectedMissingApprovalID
    case malformedJSON
    case unknownEvent(tur: String, istek: String)
}

public enum StdioDecoder {
    public static func decode(lineData: Data) -> DecodeResult {
        guard let object = try? JSONSerialization.jsonObject(with: lineData) as? [String: Any] else {
            return .malformedJSON
        }
        guard let tur = object["tur"] as? String, !tur.isEmpty, tur.count <= 64 else {
            return .malformedJSON
        }
        guard let istek = object["istek"] as? String, !istek.isEmpty, istek.count <= 128 else {
            return .rejectedMissingRequestID(tur: tur)
        }

        switch tur {
        case "basladi":
            return .event(.basladi(istek: istek))

        case "durum":
            guard let olay = object["olay"] as? String, !olay.isEmpty else {
                return .malformedJSON
            }
            let veri = object["veri"] as? [String: Any]
            let adim = veri?["adim"] as? Int
            let profil = veri?["profil"] as? String
            let ekranSonucu = veri?["ekran_sonucu"] as? String
            return .event(.durum(istek: istek, olay: olay, adim: adim, profil: profil, ekranSonucu: ekranSonucu))

        case "adim_notu":
            let ekran = (object["ekran"] as? Bool) ?? false
            return .event(.adimNotu(istek: istek, ekran: ekran))

        case "arac":
            guard let ad = object["ad"] as? String, !ad.isEmpty else {
                return .malformedJSON
            }
            let uygulama = (object["uygulama"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            let sadeceOku = (object["sadece_oku"] as? Bool) ?? false
            let surus = (object["surus"] as? Bool) ?? true
            return .event(.arac(istek: istek, ad: ad, uygulama: uygulama, sadeceOku: sadeceOku, surus: surus))

        case "arac_sonuc":
            guard let ad = object["ad"] as? String, !ad.isEmpty else {
                return .malformedJSON
            }
            let ok = (object["ok"] as? Bool) ?? false
            let dogrulandi = object["dogrulandi"] as? Bool
            let sure = (object["sure"] as? NSNumber)?.doubleValue
            return .event(.aracSonuc(istek: istek, ad: ad, ok: ok, dogrulandi: dogrulandi, sure: sure))

        case "taslak":
            guard let metin = object["metin"] as? String else {
                return .malformedJSON
            }
            let gorev = object["gorev"] as? String
            let adim = (object["adim"] as? Int) ?? 1
            return .event(.taslak(istek: istek, gorev: gorev, adim: adim, metin: metin))

        case "onay":
            guard let soru = object["soru"] as? String, !soru.isEmpty, soru.count <= 128 else {
                return .rejectedMissingApprovalID
            }
            guard let baslik = object["baslik"] as? String, !baslik.isEmpty else {
                return .malformedJSON
            }
            let ayrinti = (object["ayrinti"] as? String) ?? ""
            return .event(.onay(istek: istek, soru: soru, baslik: baslik, ayrinti: ayrinti))

        case "sonuc":
            guard let durum = object["durum"] as? String, !durum.isEmpty else {
                return .malformedJSON
            }
            let gorev = object["gorev"] as? String
            let yanit = (object["yanit"] as? String) ?? ""
            let kanit = object["kanit"] as? String
            let sure = (object["sure"] as? NSNumber)?.doubleValue
            let ekranSonucu = object["ekran_sonucu"] as? String
            return .event(.sonuc(
                istek: istek,
                gorev: gorev,
                durum: durum,
                yanit: yanit,
                kanit: kanit,
                sure: sure,
                ekranSonucu: ekranSonucu,
                hassas: (object["hassas"] as? Bool) ?? true,  // alan yoksa gizli say (fail-closed)
                teslim: ((object["teslim"] as? [Any]) ?? []).compactMap(DeliveredFile.init(json:)),
                devam: (object["devam"] as? Bool) ?? false
            ))

        case "geri_alindi":
            return .event(.geriAlindi(istek: istek, gorev: (object["gorev"] as? String) ?? "",
                                      veriler: ((object["veriler"] as? [Any]) ?? []).compactMap(UndoResult.init(json:))))

        case "gecmis":
            guard let rawList = object["veriler"] as? [[String: Any]] else {
                return .malformedJSON
            }
            var entries: [HistoryEntry] = []
            entries.reserveCapacity(rawList.count)
            for (index, item) in rawList.enumerated() {
                guard let role = item["role"] as? String, let content = item["content"] as? String else {
                    continue
                }
                entries.append(HistoryEntry(id: "hist-\(index)-\(role)", role: role, content: content))
            }
            let ozel = (object["ozel"] as? Bool) ?? false
            return .event(.gecmis(istek: istek, veriler: entries, ozel: ozel))

        case "hafiza":
            guard let rawList = object["veriler"] as? [[String: Any]] else {
                return .malformedJSON
            }
            var records: [MemoryRecord] = []
            records.reserveCapacity(rawList.count)
            for item in rawList {
                guard let konu = item["konu"] as? String,
                      let kategori = item["kategori"] as? String,
                      let bilgi = item["bilgi"] as? String,
                      let tarih = item["tarih"] as? String else {
                    continue
                }
                let gecerli = (item["gecerli"] as? Bool) ?? true
                records.append(MemoryRecord(konu: konu, kategori: kategori, bilgi: bilgi, tarih: tarih, gecerli: gecerli))
            }
            return .event(.hafiza(istek: istek, veriler: records))

        case "hafiza_sonuc":
            guard let islem = object["islem"] as? String, let durum = object["durum"] as? String else {
                return .malformedJSON
            }
            let result = MemoryMutationResult(
                islem: islem,
                durum: durum,
                dogrulandi: object["dogrulandi"] as? Bool,
                bilgi: object["bilgi"] as? String,
                neden: object["neden"] as? String,
                hata: object["hata"] as? String
            )
            return .event(.hafizaSonuc(istek: istek, result: result))

        case "yeni":
            return .event(.yeni(istek: istek))

        case "sistem_durumu":
            let omlx = (object["omlx"] as? Bool) ?? false
            let model = (object["model"] as? String) ?? "Qwen4"
            let freefall = (object["freefall"] as? Bool) ?? false
            let ocr = (object["ocr"] as? Bool) ?? false
            let whisper = (object["whisper"] as? Bool) ?? false
            let googleRaw = (object["google"] as? String) ?? "kapali"
            let google = GoogleConnectionMode(rawValue: googleRaw) ?? .kapali
            return .event(.sistemDurumu(
                istek: istek,
                status: SystemHealthStatus(
                    omlx: omlx,
                    model: model,
                    freefall: freefall,
                    ocr: ocr,
                    whisper: whisper,
                    google: google,
                    omlxSurec: (object["omlx_surec"] as? Bool) ?? false,
                    permissions: MacPermissions(json: object["izinler"]),
                    monitoring: MonitoringLinks(json: object["izleme"]),
                    cloud: (object["bulut"] as? Bool) ?? false,
                    link: (object["baglanti"] as? String).flatMap(ModelLink.init) ?? .ready
                )
            ))

        case "model_baslat":
            return .event(.modelBaslat(istek: istek))

        case "ses_metin":
            return .event(.sesMetin(istek: istek, metin: (object["metin"] as? String) ?? ""))

        case "bugun":
            return .event(.bugun(istek: istek, ozet: decodeToday(object)))

        case "gecmis_yuklendi":
            return .event(.gecmisYuklendi(istek: istek, adet: (object["adet"] as? Int) ?? 0))

        case "model_ayar":
            guard let secim = ModelSelection(json: object["secim"]) else { return .malformedJSON }
            let saglayicilar = ((object["saglayicilar"] as? [Any]) ?? []).compactMap(ModelProvider.init)
            return .event(.modelAyar(istek: istek, ayar: ModelSettings(selection: secim, providers: saglayicilar)))

        case "model_listesi":
            return .event(.modelListesi(istek: istek, saglayici: (object["saglayici"] as? String) ?? "",
                                        modeller: ((object["modeller"] as? [Any]) ?? []).compactMap(ModelInfo.init)))

        case "model_secildi":
            guard let secim = ModelSelection(json: object["secim"]) else { return .malformedJSON }
            return .event(.modelSecildi(istek: istek, secim: secim))

        case "hata":
            let kod = (object["kod"] as? String) ?? "bilinmeyen"
            return .event(.hata(istek: istek, kod: kod, neden: object["neden"] as? String))

        default:
            return .unknownEvent(tur: tur, istek: istek)
        }
    }

    private static func part(_ raw: Any?) -> [String: Any]? {
        guard let d = raw as? [String: Any], let durum = d["durum"] as? String, durum == "tamam" else { return nil }
        return d
    }

    private static func decodePart<V>(_ raw: Any?, _ build: ([String: Any]) -> V) -> TodayPart<V> {
        if let d = raw as? [String: Any], (d["durum"] as? String) == "kapali" { return .closed }
        guard let ok = part(raw) else { return .error }
        return .ok(build(ok))
    }

    static func decodeToday(_ o: [String: Any]) -> TodaySummary {
        TodaySummary(
            takvim: decodePart(o["takvim"]) { d in
                ((d["etkinlikler"] as? [[String: Any]]) ?? []).map {
                    CalendarEventItem(saat: ($0["saat"] as? String) ?? "", baslik: ($0["baslik"] as? String) ?? "", yer: ($0["yer"] as? String) ?? "")
                }
            },
            posta: decodePart(o["posta"]) { d in
                let ilk = ((d["ilk"] as? [[String: Any]]) ?? []).map {
                    MailItem(gonderen: ($0["gonderen"] as? String) ?? "", konu: ($0["konu"] as? String) ?? "")
                }
                return MailSection(sayi: (d["sayi"] as? Int) ?? ilk.count, ilk: ilk)
            },
            hatirlatici: decodePart(o["hatirlatici"]) { d in
                ((d["ogeler"] as? [[String: Any]]) ?? []).map {
                    ReminderItem(baslik: ($0["baslik"] as? String) ?? "", tarih: ($0["tarih"] as? String) ?? "")
                }
            }
        )
    }
}
