# B1 — Ko‘p trekli timeline arxitekturasi

**Loyiha:** AI Editor / KARIMOV PRODUCTION  
**Holat:** B1.1–B1.6 timeline yadrosi/XML serializer, B6 profile-to-timeline mapping va B7 profile-specific visual quality thresholds implementatsiya qilindi. Premiere import/vizual tasdiq hali bajarilmagan.

## 1. Asosiy qarorlar

1. Timeline vaqti faqat butun sequence frame’da saqlanadi. Sekundli float vaqt kanonik modelda ishlatilmaydi.
2. Video manba vaqti native frame’da: source in/out va source FPS numerator/denominator.
3. Audio manba vaqti sample’da: source in/out samples va sample rate. Audio vaqtini video FPS orqali taxmin qilish mumkin emas.
4. Barcha interval yarim ochiq: [in, out). Davomiylik out minus in.
5. Har bir track va clip barqaror, unikal ID oladi.
6. Track turi VIDEO/AUDIO, track roli esa alohida tushuncha.
7. Video fayldagi original audio alohida AUDIO clip sifatida ifodalanadi va video clip ID’siga link qilinadi.
8. Asl media read-only. XML manba yo‘llariga havola qiladi, media nusxalanmaydi, ko‘chirilmaydi va o‘zgartirilmaydi.
9. Asosiy video trek, overlay va audio treklar uchun overlap qoidalari alohida.
10. Noma’lum transition yoki color effekt jim tashlab yuborilmaydi. Exporter aniq unsupported xatosi beradi.
11. EDL schema v2 birdaniga yaroqsiz qilinmaydi. V2 dan V3 ga adapter/migratsiya bo‘ladi.
12. XML yaratilishi Premiere importi muvaffaqiyatli bo‘lganini anglatmaydi. Real tekshiruv C1/C2 bosqichida, alohida ruxsat bilan.
13. Multicamera audio tahlili sub-frame offsetni sekundlarda saqlaydi; sequence frame’ga yaxlitlash faqat timeline placement chegarasida bajariladi. Bu per-file constant offset hisobidir, variable drift correction emas.

## 2. Track modeli

TimelineTrack maydonlari:

| Maydon | Turi | Maqsad |
|---|---|---|
| track_id | string | Unikal identifikator |
| media_type | VIDEO / AUDIO | Premiere media turi |
| role | enum | Ijodiy vazifa |
| index | positive int | O‘z media turidagi trek raqami |
| name | string | Ko‘rinadigan nom |
| enabled | bool | Trek faolmi |
| muted | bool | Audio mute |
| locked | bool | UI tahririni cheklash |
| gain_db | finite number | Audio trek gain |
| pan | -1.0…1.0 | Audio panorama |

Video rollari: MAIN_VIDEO, BROLL, OVERLAY, TITLE.  
Audio rollari: ORIGINAL_AUDIO, VOICEOVER, MUSIC, SFX.

Media type va role mosligi tekshiriladi. track_id hamda (media_type, index) juftligi unikal bo‘ladi.

Tavsiya etilgan boshlang‘ich layout:

| Media | Index | Role | Nom |
|---|---:|---|---|
| VIDEO | 1 | MAIN_VIDEO | Asosiy video |
| VIDEO | 2 | BROLL | B-roll |
| VIDEO | 3 | OVERLAY | Overlay |
| VIDEO | 4 | TITLE | Sarlavha/grafika |
| AUDIO | 1 | ORIGINAL_AUDIO | Kamera ovozi |
| AUDIO | 2 | VOICEOVER | Diktor |
| AUDIO | 3 | MUSIC | Musiqa |
| AUDIO | 4 | SFX | Effektlar |

Bu boshlang‘ich layout, qat’iy trek limiti emas.

## 3. Clip modeli

Video va audio kliplar typed model sifatida ajratiladi.

### Video clip

- clip_id, track_id, media_id
- source_in_frames, source_out_frames
- source_fps_num, source_fps_den
- record_in_frames, record_out_frames
- speed (birinchi iteratsiyada faqat 1.0)
- enabled, opacity
- transition bog‘lanishlari
- color_look
- linked_audio_policy: separate / disabled / linked

Source va record davomiyliklari FPS nisbatiga mos tekshiriladi.

### Audio clip

- clip_id, track_id, media_id
- source_in_samples, source_out_samples, source_sample_rate
- record_in_frames, record_out_frames
- gain_db, pan, muted
- fade_in_frames, fade_out_frames
- linked_clip_id (original kamera ovozi uchun)
- audio_role: ORIGINAL_AUDIO / VOICEOVER / MUSIC / SFX

Audio sample/frame konvertatsiyasi rational arithmetic bilan bajariladi. Oraliq hisoblarda float ishlatilmaydi.

### Original kamera ovozi

Video klipning audio qismi yashirin xususiyat bo‘lib qolmaydi, alohida audio clip bo‘ladi:

- linked_clip_id video clip ID’siga teng.
- Record in/out video clip bilan bir xil.
- Source sample in/out ffprobe audio stream timing’dan olinadi.
- Audio ORIGINAL_AUDIO trekka joylashadi.
- Mute/gain/fade mustaqil boshqariladi, source fayl o‘zgarmaydi.
- Audio stream mavjud bo‘lmasa, soxta audio clip yaratilmaydi.

A11 uchun muhim qoida: Premiere XML’da video clipitem va bog‘langan audio clipitem alohida chiqariladi.

## 4. Transition modeli

Transition ikki qo‘shni video clip orasidagi alohida bog‘lanish:

- transition_id
- from_clip_id, to_clip_id
- kind: dissolve, whip_pan, zoom_blur, glitch, film_burn, fade_from_black, fade_to_black
- duration_frames
- alignment: center / start / end
- parameters: faqat shu effect uchun ruxsat etilgan schema

Cut alohida obyekt talab qilmaydi. Transition uchun ikki tomonda yetarli source handle bo‘lishi shart. Record interval overlap transition davomiyligiga mos bo‘ladi. Exporter qo‘llamaydigan effect’ni cut’ga jim aylantirmaydi. Birinchi iteratsiyada faqat FCP7 XML’da ishonchli ifodalanadigan effect’lar eksport qilinadi; qolganlari CEP qo‘llovigacha unsupported/pending bo‘ladi.

## 5. Color Look modeli

ColorLook:
- look_id, schema_version, enabled
- exposure, contrast, saturation, temperature, tint kabi chegaralangan parametrlar
- lut_asset_id (ixtiyoriy, tasdiqlangan ilova asset katalogiga havola)
- intensity 0…1

XML ichiga ixtiyoriy tashqi skript yoki erkin fayl yo‘li kiritilmaydi. LUT faqat tasdiqlangan ilova asset katalogidan resolve qilinadi. XML/CEP qo‘llovi tasdiqlanmagan parametrlar “qo‘llandi” deb ko‘rsatilmaydi, capability report’da pending bo‘ladi.

## 6. Audio miks modeli

Birinchi versiyada:
- Track gain va clip gain, dB.
- Clip pan.
- Fade-in/fade-out sequence frame’da.
- Mute/enable.
- Original audio, voiceover, music va SFX alohida treklar.
- Uzun musiqa timeline oxirida trim qilinadi; qisqa musiqa jim joyni avtomatik to‘ldirmaydi.
- Ducking, compressor va limiter keyingi bosqich. Hozircha avtomatik ducking bor deb ko‘rsatilmaydi.

Gain tartibi: source clip gain → track gain → fade envelope → master mix. Master loudness maqsadi B9 render siyosatida belgilanadi.

## 7. EDL V3 kontrakti

Yuqori darajadagi hujjat:
- schema_version: 3
- sequence: fps, width, height, audio sample rate, timecode/display format
- tracks: TimelineTrack[]
- clips: typed video/audio clip union
- transitions: TimelineTransition[]
- metadata: app version, profile ID, created time, capability report

Majburiy validatsiya:
1. ID’lar unikal; barcha track/media/link/transition havolalari mavjud.
2. Track media_type va role mos.
3. Vaqtlar integer va interval musbat.
4. Video/audio source range media davomiyligidan chiqmaydi.
5. MAIN_VIDEO gap/overlap qoidasi transition modeliga mos.
6. BROLL/OVERLAY va audio treklarida ruxsat etilgan overlap mumkin.
7. Original audio linked video bilan record vaqtida sinxron.
8. Gain, pan, opacity, color va fade qiymatlari chegaralangan.
9. Noma’lum schema yoki effect eksportni to‘xtatadi.
10. total_frames barcha faol kliplarning eng katta record out qiymatidan olinadi.
11. Source path absolute, allowlist doirasida va read-only siyosatiga mos.

## 8. V2 dan V3 ga migratsiya

- V2 EDL video itemlari V3 MAIN_VIDEO trekka ko‘chiriladi.
- Eski track raqami video track index sifatida talqin qilinadi.
- Eski transition_in/out faqat aniq mos juftlik bo‘lsa V3 transition’ga aylantiriladi; noaniq holat xato qaytaradi.
- Eski music_id faqat musiqa source metadata mavjud bo‘lsa audio clip’ga aylantiriladi.
- V2’da original audio uchun yetarli stream/sample metadata bo‘lmasligi mumkin. Migratsiya uni taxmin qilib yaratmaydi.
- V2 hujjati joyida o‘zgartirilmaydi. Migratsiya yangi V3 obyektini yaratadi.

## 9. Premiere FCP7 XML mapping

| EDL V3 | FCP7 XML |
|---|---|
| Video track | sequence/media/video/track |
| Audio track | sequence/media/audio/track |
| Video clip | video track ichidagi clipitem |
| Audio clip | audio track ichidagi clipitem |
| Source media | qayta ishlatiladigan file node / pathurl |
| Record position | start, end |
| Source range | in, out |
| Audio stream | sourcetrack, mediatype=audio, trackindex |
| Track state | enabled, locked |
| Transition | FCP7 transition node, faqat qo‘llab-quvvatlangan effect |
| Color look | XML/CEP tasdiqlanmaguncha pending |

File ID’lar takroriy media uchun qayta ishlatiladi. Audio/video stream turi va stream index aniq yoziladi. Audio sample timing sequence frame’ga rational tarzda xaritalanadi. Har bir clipitem start/end/in/out/duration o‘zaro tekshiriladi. Track index Premiere’ning 1-based indeksiga mos. XML exporter faqat matn yaratadi, source media ochmaydi va faylga yozmaydi.

## 10. Amalga oshirish ketma-ketligi

1. B1.1: typed track, video/audio clip, transition/color schema va V2 adapter.
2. B1.2: track-role, interval, link, overlap, handle va source metadata validator.
3. B1.3: EDL builder asosiy video trekni yaratadi; audio metadata tasdiqlangandagina audio trek qo‘shadi.
4. A11: exporter’ga original clip audio qo‘shish va XML schema unit testlari.
5. B1.4: B-roll, voiceover, SFX, track index, audio gain/fade va transition XML mapping.
6. B1.5: kreativ profil trek layout, audio policy, transition va color look beradi.
7. B1.6: V3 timeline keyinchalik FFmpeg timeline renderer’ga kirish bo‘ladi.
8. C1/C2: foydalanuvchi ruxsati bilan Premiere import va vizual/audio tekshiruv.

## 11. Synthetic test rejasi

- V2 → V3 oddiy EDL migratsiyasi.
- Mixed FPS video.
- 44.1 kHz va 48 kHz audio sample mapping.
- Original audio link synchronization.
- Track-role nomuvofiqligi.
- Duplicate ID va dangling reference.
- Main video gap, ruxsatsiz overlap, transition overlap.
- B-roll/voiceover overlap.
- Audio trim, fade, gain, pan chegaralari.
- Transition handle yetishmasligi.
- Unsupported effect fail-closed.
- Path validation va source read-only policy.
- XML parse va har bir track media type.
- Mavjud V2 testlari regression.

## 12. Hozircha qilinmaydi

- Haqiqiy foydalanuvchi video/audio’sini ochish yoki tahlil qilish.
- Premiere’ni ishga tushirish, import yoki render.
- Asl media yoki .prproj fayllariga yozish.
- Foydalanuvchi media’sini output/cloud’ga ko‘chirish.
- Qo‘llanmagan Premiere effect ishlaydi deb ko‘rsatish.
- Eski EDL V2 hujjatlarini joyida o‘zgartirish.

## 13. B1.1 — implementatsiya holati (2026-11-14)

Yaratilgan:
- src/wedding_editor/core/timeline_v3.py — mustaqil, immutable Pydantic V3 model.
- tests/unit/test_timeline_v3.py — 25 ta synthetic unit test.
- backups/B1.1-* — o‘zgartirishlardan oldingi nusxalar; har bir nusxa SHA-256 bilan tekshirilgan.

Kod bilan tasdiqlangan qamrov:
- VIDEO/AUDIO track va rol mosligi, unikal track/clip/transition ID.
- Video source timing native frame’da, audio source timing sample’da.
- Sequence FPS bilan source/record davomiylik mosligi rational arithmetic orqali.
- Original audio klipi video klipga bog‘lanishi va record interval sinxronligi.
- MAIN_VIDEO gap/overlap qoidalari; overlap faqat yonma-yon kliplar orasidagi aniq transition bilan.
- B-roll/overlay/audio qatlamlari uchun mustaqil interval.
- Audio gain/pan/fade chegaralari va deklarativ ColorLook.

Tekshiruv dalillari:
- pytest tests/unit/test_timeline_v3.py: 25 passed.
- Yangi modul statement coverage: 90%; umumiy coverage terminal hisobotida 89.51%.
- ruff check src tests backend: PASS.
- mypy src backend: 54 source files, no issues.
- Umumiy pytest: 659 passed, 2 setup errors, 1 deselected. Ikkala error tests/unit/test_gui_window.py dagi Tk GUI fixture’ni yaratishda; Python 3.12 muhitidagi Tcl/Tk kutubxonalarida entry.tcl va boshqa yordamchi fayllar yetishmaydi. Bu xato yangi timeline modulidan kelib chiqmagan.
- COVERAGE_FILE vaqtinchalik katalogga yo‘naltirildi; loyiha ildizidagi mavjud .coverage fayli o‘zgartirilmadi.

Chegaralar:
- V3 model hozircha edl_builder, xml_exporter, automation yoki GUI’ga ulanmagan.
- V2 → V3 migratsiya adapteri hali yozilmagan.
- Premiere XML’da multi-track/audio/transition/color eksporti hali bajarilmagan.
- Hech qanday source media, .prproj yoki Premiere jarayoni ochilmadi.

Keyingi ish tartibi: A11 original klip audiosini XML eksportga qo‘shish; so‘ng B1.2 V3 validator/migratsiya va multi-track exporter integratsiyasiga qaytish.

## 14. Ikki model qatlamining vazifasi

Loyihada oldindan mavjud bo‘lgan core/timeline_models.py va B1.1 davomida yaratilgan core/timeline_v3.py bir xil vazifani takrorlamaydi:

- timeline_models.py — loyiha/tahrirlash qatlamining kengroq modeli: media katalogi, tracklar, video/audio/subtitle/graphic kliplar, transform, effect intent, color intent va Premiere imkoniyatlarini belgilash.
- timeline_v3.py — eksport/ijro rejasining qat’iy, normallashtirilgan kontrakti: video manba frame’lari, audio manba sample’lari, alohida typed audio cliplar, sequence-frame joylashuvi va transition overlap validatsiyasi.

Keyingi B1.2 bosqichida ular orasidagi adapter aniq yoziladi. Hozircha ikkala model ham asosiy avtomatik montaj builder’iga ulanmagan; bu hujjatda ular orasidagi konvertatsiya tayyor deb da’vo qilinmaydi.

## 15. A11 — original audio XML eksporti va pipeline ulanishi (2026-11-14)

Implementatsiya:
- analysis/xml_exporter.py ichida AudioStreamInfo qo‘shildi: source audio track index, sample rate, channel count, sample davomiyligi va start offset.
- XML exporter har bir video EDL clip uchun tegishli audio stream clipitem’larini alohida audio trekka chiqaradi. Bir nechta audio stream alohida tracklarda ifodalanadi.
- Musiqa treki source audio treklar bilan bir xil XML audio section ichida chiqariladi.
- Audio sample pozitsiyalari source FPS va sample rate’dan Fraction asosida hisoblanadi. Audio stream davomiyligi tanlangan video range’ni qoplamasa, eksport fail-closed xato beradi.
- Hozircha nol bo‘lmagan audio stream start offset qo‘llab-quvvatlanmaydi; bunday metadata yashirincha siljitilmaydi, aniq xato beradi.
- core/ingest.py FFprobe audio stream duration, duration_ts, time_base, start_time va start_pts maydonlarini metadata-only index’da saqlaydi.
- automation.py shu metadata’dan AudioStreamInfo tuzadi va XML exporter’ga uzatadi.
- auto_report.json ga original_audio_included va original_audio_track_count maydonlari qo‘shildi.

Tekshiruv dalillari:
- test_xml_exporter.py + test_automation.py + test_ingest.py: **33 passed**.
- To‘liq suite, test_gui_window.py faylisiz: **621 passed**.
- ruff check src tests backend: PASS.
- mypy src backend: **55 source files, no issues**.
- test_gui_window.py alohida muhit muammosiga ega: Python 3.12 o‘rnatmasida Tcl/Tk yordamchi fayllari yetishmaydi. Ushbu GUI fixture xatosi A11 audio o‘zgarishlariga aloqador emas.
- Coverage urinishida OpenCV/NumPy importi test collection vaqtida “cannot load module more than once” xatosini berdi; A11 uchun coverage foizi hozircha tasdiqlanmagan.
- Sinovlar faqat synthetic index va vaqtinchalik test fayllaridan foydalandi. Haqiqiy media va Premiere ochilmadi.

Chegaralar:
- XML audio clipitem generatsiyasi unit test bilan tasdiqlangan, lekin Premiere Pro ichida real import qilinmagan.
- XML audio clipitem’lar video bilan bir xil record start/end qiymatida joylashadi; Premiere’dagi link/group semantikasi C1/C2 da tekshirilishi kerak.
- Noldan farqli audio stream start offset hozircha qo‘llanmaydi.
- EDL V3 hali builder va exporter’ning umumiy kirish kontrakti emas. A11 amaldagi EDL v2 eksport yo‘lini kengaytirdi.

Keyingi tartib: B1.2 — timeline_models.py ↔ timeline_v3.py adapteri va track/clip mapping validatsiyasi; keyin multi-track XML’da B-roll, voiceover, transition va color capability mapping.

## 16. B1.2 — project timeline to EDL adapter (2026-11-14)

Yaratilgan:
- analysis/timeline_adapter.py — project modeldan EDL V3 ga pure adapter.
- tests/unit/test_timeline_adapter.py — 13 ta synthetic test.

Hozirgi qo‘llab-quvvatlanadigan mapping:
- VIDEO → MAIN_VIDEO.
- VIDEO_OVERLAY → BROLL.
- AUDIO_SOURCE → ORIGINAL_AUDIO.
- AUDIO_DIALOGUE → VOICEOVER track mapping (hozircha tashqi audio clip eksporti adapterda yo‘q).
- AUDIO_MUSIC → MUSIC track mapping (musiqa A11 pipeline yo‘lida alohida beriladi).
- AUDIO_SFX → SFX track mapping.
- Video klipdagi AudioPlacement original audio’ni alohida AUDIO clip qilib chiqaradi; stream ID, sample rate, source sample range va full sample duration tekshiriladi.
- Resolved ColorIntent’ning whitelist parametrlarini ColorLook’ga o‘tkazadi.
- Default transform va opacity saqlanadi.

Fail-closed chegaralar:
- Subtitle/graphic track va clip.
- Tashqi AUDIO cliplar; project modelida ular hali sample-based source timing bilan ifodalanmagan.
- Noma’lum effect, retiming va transform’ning position/scale/rotation parametrlari.
- Non-cut transition; project modelidagi handle semantikasi EDL V3 overlap semantikasiga hali normallashtirilmagan.
- Bir nechta MAIN_VIDEO track, takroriy track order, audio stream duration metadata yo‘qligi.
- Adapter hech qanday media ochmaydi va fayl yozmaydi.

Tekshiruv:
- tests/unit/test_timeline_adapter.py: 13 passed.
- Ruff va mypy adapter moduli bo‘yicha PASS.

Integratsiya holati:
- Adapter hozircha automation pipeline yoki GUI’dan chaqirilmaydi.
- A11 amaldagi EDL v2 automation yo‘lida original audio va musiqa XML’ga chiqaradi.
- External audio cliplar uchun sample-based model va adapter mapping B1.3 da qo‘shildi. Keyingi bosqich: transition handle normalization, adapter’ni EDL builder/automation bilan ulash va V3 multi-track XML mapping.



## 17. B1.3 — sample-based tashqi audio va adapter mapping (2026-11-14)

### Model o‘zgarishlari
- AudioStream.duration_samples qo‘shildi. To‘liq davomiylik bo‘lmasa, exporter taxminiy qiymat yasamaydi.
- AudioPlacement gain, pan bilan birga fade_in_frames va fade_out_frames ni saqlaydi.
- ClipKind.AUDIO endi sample-based source range orqali ifodalanadi: AudioPlacement.sample_start, sample_end, sample_rate va ixtiyoriy/zarur holatda stream_id.
- Audio klipning timeline joylashuvi sequence frame’da qoladi; manba joylashuvi sample’da qoladi.
- Audio-only media uchun video FPS talab qilinmaydi.
- Video klipning embedded original audiosi va mustaqil voiceover/music/SFX klipi bir-biridan ajratildi.

### Adapter mapping
- AUDIO_SOURCE → ORIGINAL_AUDIO.
- AUDIO_DIALOGUE → VOICEOVER.
- AUDIO_MUSIC → MUSIC.
- AUDIO_SFX → SFX.
- 44.1 kHz va 48 kHz streamlar native sample rate bilan saqlanadi; V3 rational timebase tekshiruvi record frame davomiyligini tekshiradi.
- Clip gain, pan, mute/disabled holati va fade davomiyligi V3 AudioClip’ga o‘tadi.
- Audio stream ID berilmagan bo‘lsa, faqat bitta stream mavjud bo‘lganda avtomatik tanlanadi. Multi-stream media’da stream ID aniq ko‘rsatilishi shart.
- Streamning to‘liq sample davomiyligi AudioStream.duration_samples yoki adapterga berilgan authoritative metadata’dan olinadi.
- Original audio uchun detached policy avtomatik linked clip sifatida eksport qilinmaydi; alohida audio clip yaratish talab qilinadi.
- Legacy frame-based ClipKind.AUDIO loyihalari model darajasida o‘qilishi saqlanadi, lekin EDL V3 ga jim konvertatsiya qilinmaydi. Eksport oldidan sample-based migratsiya talab qilinadi.

### Test dalillari
- Timeline model + adapter + V3 testlari: **61 passed**.
- To‘liq suite, muhitdagi Tcl/Tk yetishmovchiligi sabab tests/unit/test_gui_window.py faylisiz: **644 passed**.
- Ruff: src tests backend — PASS.
- Mypy: src backend — **55 source files, no issues**.
- Testlar synthetic media metadata’dan foydalandi. Source video/audio fayllari ochilmadi, o‘qilmadi yoki o‘zgartirilmadi.

### Chegaralar
- project_to_edl_v3 pure adapter; u media ochmaydi va fayl yozmaydi.
- Adapter hali edl_builder.py, automation.py yoki GUI pipeline’dan chaqirilmaydi.
- Mustaqil audio cliplar V3 modelga o‘tadi, ammo V3 XML exporter va Premiere multi-track import hali yo‘q.
- Non-cut transition handle normalization, subtitle/graphic export, effect mapping va to‘liq transform mapping keyingi bosqichda.
- A11 dagi amaldagi XML original audio/music yo‘li EDL V2 pipeline’da qolmoqda; bu B1.3 V3 audio mapping bilan hali birlashtirilmagan.
- Premiere real import/render bajarilmadi.

### Keyingi tartib
1. B1.4 transition-handle normalization bajarildi.
2. B1.5: EDL V3 adapter’ni builder/automation bilan ulash; avval synthetic-only contract test.
3. B1.6: V3 video/audio multi-track FCP7 XML serializer va XML schema testlari.
4. C1/C2: faqat alohida foydalanuvchi ruxsati bilan Premiere import, trek tartibi, audio sync va transition vizual tekshiruvi.


## 18. B1.4 — rational transition-handle normalization (2026-11-14)

### Qabul qilingan vaqt modeli
- Project timeline’da ikki qo‘shni MAIN_VIDEO klipning record chegaralari cut nuqtasida tutashadi.
- Project transition.duration_frames sequence frame’da; outgoing_handle_frames va incoming_handle_frames manba klipning native source frame’larida.
- Transition EDL V3’da centered overlap sifatida normallashtiriladi.
- D frame transition uchun outgoing record extension ceil(D/2), incoming record extension floor(D/2).
- Har bir tomondagi kerakli source handle sequence FPS va shu klipning native source FPS nisbati bilan Fraction arithmetic orqali hisoblanadi; nearest integer source frame qo‘llanadi.
- Source handle yetarli bo‘lmasa, source range media chegarasidan chiqsa yoki record/source vaqt mos kelmasa, adapter aniq xato bilan to‘xtaydi.
- CUT transition V3 transition obyektiga aylantirilmaydi va overlap hosil qilmaydi.

### Qo‘llab-quvvatlanadigan effect mapping
- DISSOLVE, FADE_FROM_BLACK, FADE_TO_BLACK, WHIP_PAN, ZOOM_BLUR, GLITCH, FILM_BURN V3 transition turiga xaritalanadi.
- Transition faqat yagona MAIN_VIDEO trekda qo‘llanadi. B-roll/overlay transition hozircha fail-closed.
- Transition overlap V3 TimelineTransition duration bilan aniq teng bo‘lishi shart.
- Har bir klipning source in/out va record in/out qiymatlari transition handle’lari hisobga olingan holda yangilanadi; source media o‘zgarmaydi.

### Original kamera ovozi sinxronligi
- Transition sabab video klip uzaytirilsa/qisqarsa, linked ORIGINAL_AUDIO sample range ham sequence frame davomiyligiga mos kengaytiriladi.
- Audio sample handle sample rate va sequence FPS’dan Fraction arithmetic bilan hisoblanadi.
- Audio stream sample chegarasidan chiqish yoki manfiy sample pozitsiyasi fail-closed xato beradi.
- Transition’ning outgoing tomonida audio fade-out, incoming tomonida fade-in qo‘shiladi. V3 linked audio record in/out video klip bilan aynan teng bo‘lib qoladi.
- Bu V3 model darajasidagi audio crossfade intent; FCP7 XML exporter va Premiere ichidagi real audio crossfade hali tasdiqlanmagan.

### Test dalillari
- Adapter + V3 timeline testlari: **53 passed**.
- Barcha yetti transition effect mapping test qilindi.
- 25 FPS transition overlap va linked original audio sample/fade synchronization test qilindi.
- 60 FPS source / 25 FPS sequence holatida yetarli bo‘lmagan source handle rad etilishi test qilindi.
- CUT transition overlap yaratmasligi test qilindi.
- To‘liq suite, Tcl/Tk yetishmovchiligi bo‘lgan GUI test faylisiz: **652 passed**.
- Ruff: src tests backend — PASS.
- Mypy: src backend — **55 source files, no issues**.

### Chegaralar
- Transition overlap modeli faqat MAIN_VIDEO uchun; overlay transition keyingi iteratsiya.
- Project modelda transition alignment tanlovi yo‘q; hozir barcha transition’lar centered.
- Effect parameters, real Premiere transition presets va transition-specific color/effect rendering hali yo‘q.
- V3 multi-track XML serializer va automation pipeline integratsiyasi bajarilmagan.
- Sinovlar synthetic metadata bilan bajarildi. Source media, .prproj va Premiere ochilmadi yoki o‘zgartirilmadi.

### Keyingi bosqich
B1.5 protected automation entry point bajarildi. Keyingi bosqich: B1.6 — EDL V3 va media manifest’dan FCP7 multi-track XML serializer yaratish; V2 XML exporter va amaldagi auto pipeline o‘zgarishsiz qoladi.


## 19. B1.5 — protected EDL V3 automation export (2026-11-14)

### Yangi automation entry point
- wedding_editor.automation.export_project_timeline(project, source_root, policy) qo‘shildi.
- Mavjud run_auto_pipeline V2 yo‘li o‘zgartirilmadi; u avvalgidek V2 EDL va mavjud XML exporter’dan foydalanadi.
- Yangi funksiya TimelineProject’ni V3 adapter orqali tekshiradi va alohida yangi output run papkasiga EDL V3 JSON yozadi.
- Har bir MediaAsset.media_ref relative path bo‘lishi shart; absolute path, drive-qualified path, traversal va approved SOURCE root tashqarisiga chiqish rad etiladi.
- Media path’lar resolve/is_file va ProtectionPolicy orqali tekshiriladi. Media kontenti o‘qilmaydi, hash qilinmaydi, nusxalanmaydi yoki ko‘chirilmaydi.
- Bir nechta media ID bir xil canonical source path’ga ishora qilsa, noaniqlik sabab eksport rad etiladi.
- Timeline yoki path validatsiyasi xato bersa, output papkasi umuman egallanmaydi.

### Yoziladigan derived artefaktlar
- edl_v3.json — typed, validated multi-track timeline.
- media_manifest.json — media ID, relative media_ref, media type, video duration/FPS va audio stream sample metadata. Absolute source root yozilmaydi, content hash yaratilmaydi.
- timeline_report.json — track/clip/transition soni, duration, output path va safety status.
- Report holati validated_edl_v3. XML/Premiere tayyor deb ko‘rsatilmaydi; xml_export_status pending_v3_serializer.

### Test dalillari
- tests/unit/test_automation_v3.py: **6 passed**.
- Synthetic project ichida MAIN_VIDEO, B-roll, ORIGINAL_AUDIO, VOICEOVER, MUSIC, SFX va dissolve transition birgalikda eksport qilindi.
- Relative path traversal, missing media, duplicate canonical path, approved SOURCE root tashqarisi va adapter failure output yaratmasdan rad etilishi test qilindi.
- Source synthetic fayllarning SHA-256 qiymatlari eksportdan oldin/keyin teng.
- To‘liq suite, Tcl/Tk yetishmovchiligi bo‘lgan tests/unit/test_gui_window.py faylisiz: **658 passed**.
- Ruff: src tests backend — PASS.
- Mypy: src backend — **55 source files, no issues**.

### Chegaralar
- V3 export entry point EDL JSON va media manifest yaratadi, FCP7 XML yaratmaydi.
- run_auto_pipeline hozircha V2 yo‘lida qoladi; yangi V3 funksiya alohida chaqiriladi va GUI’dan ulanmagan.
- V3 serializer, audio track XML, B-roll XML, transition XML, clip gain/fade XML va Premiere import hali bajarilmagan.
- Haqiqiy source media, .prproj yoki Premiere ochilmadi yoki o‘zgartirilmadi.

### Keyingi bosqich
B1.6 multi-track FCP7 XML serializer va optional automation integration bajarildi. Keyingi bosqich: audio gain/pan/fade XML mapping, qo‘shimcha transition effect’lar va undan keyin alohida ruxsat bilan Premiere C1/C2 import sinovi.


## 20. B1.6 — FCP7 XML multi-track serializer (2026-11-14)

### V3 contract kengayishi
- AudioClip.source_stream_id qo‘shildi. Har bir V3 audio klip qaysi manba audio stream’dan foydalanishini aniq saqlaydi.
- Adapter external audio va linked ORIGINAL_AUDIO uchun source_stream_id ni project AudioStream’dan ko‘chiradi.
- XML serializer source_stream_id ni media manifest audio_streams tartibidan 1-based source track index’ga yechadi. Stream ID topilmasa, eksport rad etiladi.

### Yangi serializer
- analysis/timeline_v3_xml_exporter.py: build_fcp7_xml_v3(timeline, media_paths, media_manifest).
- FCP7 XMEML version 5 XML yaratadi; faqat string qaytaradi, fayl yozmaydi va media ochmaydi.
- MAIN_VIDEO va B-roll alohida video track’larda chiqariladi.
- VOICEOVER, MUSIC, SFX va ORIGINAL_AUDIO alohida audio track’larda chiqariladi.
- Audio source sample in/out qiymatlari sequence frame’ga rational conversion bilan o‘tkaziladi; manba sample rate va source stream track index saqlanadi.
- Track enabled/muted/locked va clip enabled/muted holatlari XML’ga o‘tadi.
- Dissolve transition overlap region’dan FCP7 Cross Dissolve transitionitem’ga chiqariladi.
- Video source file metadata, video fayl ichidagi embedded audio stream metadata, audio-only file metadata, file ID reuse, sequence frame rate, timecode, frame size va audio sample rate yoziladi.

### Optional automation integration
- export_project_timeline(..., include_fcp7_xml=True) yangi XML serializer’ni chaqiradi.
- Default include_fcp7_xml=False; V3 JSON-only export avvalgidek qoladi.
- XML serializatsiya muvaffaqiyatsiz bo‘lsa, output run papkasi egallanmaydi.
- XML muvaffaqiyatli bo‘lsa timeline_v3.xml SafeWriter orqali no-clobber tarzida yoziladi va report xml_export_status=written ko‘rsatadi.
- Mavjud V2 run_auto_pipeline va V2 xml_exporter o‘zgartirilmadi.

### Fail-closed chegaralar
- Hozir faqat dissolve transition XML’ga chiqariladi. Whip pan, zoom blur, glitch, film burn va fade from/to black V3 modelda saqlanadi, ammo XML serializer ularni rad etadi.
- Audio clip/track gain, pan, fade-in/fade-out XML mapping hali yo‘q. Non-default qiymatlarda eksport rad etiladi; ularni jim tashlab ketmaydi.
- Video opacity va ColorLook XML mapping hali yo‘q; non-default qiymatlarda eksport rad etiladi.
- Track index’lar har bir media type uchun 1 dan boshlab uzluksiz bo‘lishi shart.
- XML serializer path’lar absolute ekanini tekshiradi, lekin source path authorization va file existence tekshiruvi automation entry point zimmasida.
- FCP7 XML sintaksisi va strukturasi synthetic XML parser testlaridan o‘tdi; Premiere Pro ichida import qilinib tasdiqlanmadi.

### Test dalillari
- tests/unit/test_timeline_v3_xml_exporter.py: **7 passed**, shu jumladan embedded camera audio va linked ORIGINAL_AUDIO routing.
- tests/unit/test_automation_v3.py: **8 passed**.
- To‘liq suite, Tcl/Tk yetishmovchiligi bo‘lgan tests/unit/test_gui_window.py faylisiz: **680 passed**.
- Ruff: src tests backend — PASS.
- Mypy: src backend — **56 source files, no issues**.
- Synthetic media fayllarning hash qiymatlari XML serialization davomida o‘zgarmadi.

### Keyingi bosqich
B1.7 — audio gain/pan/fade keyframe mapping va qolgan transition’lar uchun FCP7 effect mapping. Har bir effect alohida synthetic XML testdan o‘tmaguncha serializer uni qo‘llab-quvvatlanadi deb e’lon qilmaydi. So‘ng C1/C2 uchun Premiere import va vizual/audio tekshiruvga alohida ruxsat so‘raladi.


## 21. B6 — creative profile’dan V3 timeline template’ga mapping (2026-11-14)

### Profile konfiguratsiyasi
- creative_profiles.yaml dagi sakkiz profil uchun timeline_tracks ochiq va deklarativ belgilandi.
- Har bir profil MAIN_VIDEO trekini aynan bir marta oladi; duplicate role rad etiladi.
- VIDEO va AUDIO trek indekslari alohida, har biri 1 dan boshlab uzluksiz yaratiladi.
- Wedding va Event: MAIN_VIDEO, BROLL, ORIGINAL_AUDIO, VOICEOVER, MUSIC, SFX; Wedding qo‘shimcha OVERLAY oladi.
- Commercial: MAIN_VIDEO, BROLL, OVERLAY, VOICEOVER, MUSIC, SFX.
- Product: MAIN_VIDEO, BROLL, OVERLAY, MUSIC, SFX.
- Social Reels: MAIN_VIDEO, BROLL, OVERLAY, TITLE, VOICEOVER, MUSIC, SFX.
- Automotive: MAIN_VIDEO, BROLL, OVERLAY, MUSIC, SFX.
- Custom: barcha video/audio rollari.

### Profile validatsiyasi
- camera_sync moduli ORIGINAL_AUDIO trekini talab qiladi.
- music_sync MUSIC trekini talab qiladi.
- beat/downbeat cut_on music_sync yoqilgan bo‘lishini talab qiladi.
- speech_pause cut_on ORIGINAL_AUDIO yoki VOICEOVER trekini talab qiladi.
- Profile transition turi va duration, cut mode, music_sync va executable analysis_modules template ichiga ko‘chiriladi.

### Yangi template API
- CreativeTimelineTemplate immutable V3 sequence + track layout + profile creative defaults saqlaydi.
- build_timeline_template(profile) sequence FPS, width, height, audio sample rate, trek rollari va indekslarini yechadi.
- Default color look presetlari warm_cinematic, natural, brand_clean, studio_clean, vivid_social, contrast_automotive va neutral uchun berildi.
- ColorLook template default sifatida saqlanadi; hozircha kliplarga avtomatik qo‘llanmaydi va source media rangini o‘zgartirmaydi.

### Muhim chegaralar
- Template builder metadata-only. U media tahlil qilmaydi, klip yaratmaydi va Premiere’ni boshqarmaydi.
- Profile music_sync/cut_on hozircha creative intent/default metadata; haqiqiy beat detection, speech pause detection va motion/object understanding mavjud deb da’vo qilinmaydi.
- GUI project creation va TimelineProject legacy-to-V3 project initialization bilan hali ulanmagan.

### Test dalillari
- tests/unit/test_creative_profiles.py: **14 passed**.
- Yetti profilning sequence dimensions/FPS, trek rollari, track index va analysis-module talablariga mosligi test qilindi.
- To‘liq suite, Tcl/Tk yetishmovchiligi bo‘lgan tests/unit/test_gui_window.py faylisiz: **680 passed**.
- Ruff: src tests backend — PASS.
- Mypy: src backend — **56 source files, no issues**.

### Keyingi bosqich
B7 — har bir creative profile uchun quality thresholds va quality-score mapping. Threshold’lar profile config’dan keladi, lekin quality scoring’ning mavjud o‘lchovlari bilan aniq moslashtiriladi; hali yo‘q face/stability/audio/semantic ko‘rsatkichlari bor deb ko‘rsatilmaydi.


## 22. B7 — profile-specific visual quality thresholds (2026-11-14)

### Quality model
- QualityWeights sharpness, exposure va contrast uchun uchta vazn saqlaydi; yig‘indi 1.0 bo‘lishi shart.
- QualityThresholds min_total_score, min_sharpness, min_exposure, min_contrast va selection_ratio saqlaydi.
- Har bir creative profile YAML ichida o‘z threshold/vazn konfiguratsiyasiga ega.
- CreativeTimelineTemplate quality_thresholds ni ham o‘z ichiga oladi.
- score_frame(frame, weights=...) mavjud uchta OpenCV metrikasini profile vaznlari bilan birlashtiradi.
- score_documents(..., profile=...) tanlangan profilning vazn va threshold’larini ishlatadi. automation.py V2 auto pipeline bu profile obyektini quality scorer’ga uzatadi.
- Profil berilmagan legacy chaqiruvlar oldingi 50/30/20 vazn va 70% selection ratio bilan mos ishlaydi.

### Profile threshold’lari
| Profil | Min total | Min sharpness | Min exposure | Min contrast | Selection ratio | Weight S/E/C |
|---|---:|---:|---:|---:|---:|---|
| Wedding Cinematic | 0.40 | 0.18 | 0.35 | 0.12 | 0.75 | 0.50/0.30/0.20 |
| Event Documentary | 0.32 | 0.12 | 0.40 | 0.10 | 0.95 | 0.40/0.40/0.20 |
| Commercial Brand | 0.46 | 0.25 | 0.40 | 0.20 | 0.65 | 0.45/0.25/0.30 |
| Product Showcase | 0.50 | 0.30 | 0.45 | 0.18 | 0.60 | 0.55/0.25/0.20 |
| Social Reels | 0.42 | 0.20 | 0.35 | 0.15 | 0.70 | 0.45/0.30/0.25 |
| Automotive Dynamic | 0.45 | 0.22 | 0.35 | 0.25 | 0.65 | 0.40/0.20/0.40 |
| Custom Flexible | 0.30 | 0.10 | 0.25 | 0.08 | 0.85 | 0.50/0.30/0.20 |

### Selection semantics
- Avval barcha metric floor’lar tekshiriladi; birortasidan past shot eligible ro‘yxatiga kirmaydi.
- Eligible shot’lar weighted total bo‘yicha ranking qilinadi; selection_ratio bo‘yicha yuqori natijalar tanlanadi.
- Yakuniy selected_shot_ids original chronology tartibida qaytariladi.
- Birorta shot threshold’dan o‘tmasa, MediaError bilan pipeline to‘xtaydi; past sifatli material majburan eksport qilinmaydi.
- Report quality_profile_id, quality_thresholds, eligible_count va threshold_rejected_count ni qaytaradi.

### Chegaralar
- Bu faqat uchta vizual heuristic: Laplacian sharpness, exposure va contrast.
- Face detection, camera stability, motion understanding, audio quality, speech/semantic content va object/product recognition bu scorer’da mavjud emas.
- YAML threshold’lari boshlang‘ich heuristic qiymatlar; haqiqiy footage bo‘yicha kalibrlash va inson montajchisi bilan taqqoslash B8/C7 baholash ishida bajariladi.
- Bu ish davomida foydalanuvchining source media fayllari tahlil qilinmadi; faqat synthetic frame/score testlari bajarildi.

### Test dalillari
- tests/unit/test_quality.py va tests/unit/test_creative_profiles.py: **26 passed**.
- Profile weight application, metric floors, selection ratio, chronology, duplicate IDs, no-eligible-shot fail-closed va weight normalization test qilindi.
- To‘liq suite, Tcl/Tk yetishmovchiligi bo‘lgan tests/unit/test_gui_window.py faylisiz: **680 passed**.
- Ruff: src tests backend — PASS.
- Mypy: src backend — **56 source files, no issues**.

### Keyingi bosqich
B8 — evaluation strategy: synthetic benchmark va inson baholashi uchun aniq metrikalar, test clip set, precision/recall, timeline continuity, source integrity va edit-quality acceptance criteria. Real media benchmark faqat alohida ruxsat bilan.


## 23. B8 — edit evaluation strategy (2026-11-14)

### Evaluation API
- src/wedding_editor/analysis/evaluation.py metadata-only evaluation modulini taqdim etadi.
- calculate_selection_metrics(predicted_shot_ids, reference_shot_ids) AI tanlovini inson/reference shot ID to‘plami bilan solishtiradi: precision, recall, F1 va Jaccard; takroriy yoki bo‘sh ID rad etiladi.
- evaluate_timeline_structure(timeline, profile) MAIN_VIDEO trek uzluksizligi, gap frame’lari, clip overlap/transition mosligi, profil shot-duration oralig‘i, profil trek rollari va linked audio alignment’ni tekshiradi.
- calculate_source_integrity(before, after) chaqiruvchi bergan SHA-256/hash mapping’larini taqqoslaydi; o‘zi fayllarni ochmaydi yoki hash hisoblamaydi.
- calculate_ordered_shot_metrics(...) LCS orqali predicted/reference shot ketma-ketligini o‘lchaydi.
- calculate_cut_timing_metrics(...) ketma-ket cut boundary’larni frame tolerans bilan moslashtiradi; mean/max absolute error va signed timing bias qaytaradi.
- extract_main_video_signature(...) MAIN_VIDEO clip ID tartibi va clip-start boundary frame’larini metadata’dan ajratadi.
- evaluate_edit(...) strukturaviy natija va ixtiyoriy selection/source-integrity/order/cut-timing dalillarini ai-editor-edit-evaluation/1 schema ostida jamlaydi.
- Bo‘limlar birgalikda berilmasa, masalan predicted IDs bor-u reference IDs yo‘q bo‘lsa, API aniq xato qaytaradi.

### Benchmark protokoli
1. Har bir creative profile uchun synthetic clip metadata to‘plami tuziladi; clip ID, davomiylik, tartib, track role va transition’lar oldindan belgilanadi.
2. Shot tanlovi uchun inson/reference ro‘yxati alohida saqlanadi; AI natijasi shu ro‘yxat bilan bir xil clip ID namespace’da taqqoslanadi.
3. Precision keraksiz tanlangan kadrlarni, recall reference’da kerak bo‘lgan ammo o‘tkazib yuborilgan kadrlarni, F1 ularning muvozanatini, Jaccard esa ikki tanlovning kesishma/birlashma nisbatini ko‘rsatadi.
4. Timeline tekshiruvida MAIN_VIDEO gap count/frame, unmatched overlap, transition overlap mismatch, pacing compliance, missing profile track roles va linked audio alignment failure alohida qayd etiladi.
5. Source-integrity tekshiruvi faqat oldin/keyin olingan hash mapping’lari bilan bajariladi. Haqiqiy fayl hashini olish alohida, ruxsat etilgan read-only inventory bosqichiga tegishli.
6. Har bir benchmark natijasi profile ID, evaluator schema versiyasi, test fixture versiyasi va reference ro‘yxati versiyasi bilan birga saqlanishi kerak; natijalar profil kesimida alohida ko‘riladi.

### Acceptance criteria (dastlabki)
- Source integrity: unchanged=true; changed/missing ID bo‘lmasligi.
- Timeline: main_track_gap_count=0, unmatched_overlap_count=0, transition_overlap_mismatch_count=0.
- Audio: linked_audio_alignment_failures=0.
- Profile structure: missing_profile_track_roles=[]
- Pacing: pacing_compliance_ratio=1.0 synthetic conforming fixture uchun; real montajda bu ko‘rsatkich inson review bilan talqin qilinadi.
- Shot selection: precision/recall/F1/Jaccard natijalari qayd etiladi; real production threshold’lari benchmark dataset va montajchi kelishuvisiz belgilanmaydi.
- Bu mezonlar dastlabki texnik gate’lardir, estetik sifat yoki AI insondan yaxshi montaj qiladi degan da’vo emas.

### Chegaralar va xavfsizlik
- Evaluator faqat TimelineV3 va berilgan hash/ID metadata’sini o‘qiydi; source foto/video ochmaydi, render qilmaydi va Premiere project’ni o‘zgartirmaydi.
- Source integrity funksiyasi hashlarni o‘zi hisoblamaydi; noto‘g‘ri yoki to‘liq bo‘lmagan caller mapping natijani chalg‘itishi mumkin.
- Selection set metrikasi faqat ID overlap’ini o‘lchaydi; alohida LCS order metrikasi ketma-ketlikni o‘lchaydi. Ikkalasi ham shot semantik mosligi, beat/speech sync yoki vizual estetikani baholamaydi.
- Cut timing metrikasi faqat clip boundary frame’larini taqqoslaydi; audio waveform yoki beat alignment’ni o‘lchamaydi.
- Transition tekshiruvi timeline’dagi clip overlap va transition metadata mosligini o‘lchaydi; transition ko‘rinishi yoki render sifati tekshirilmaydi.
- Inson montajchisi bilan haqiqiy C7 taqqoslash uchun rozilik berilgan reference edit, mos source material, profil, baholash rubrikasi va blind review protokoli kerak. Real media bilan ishlashdan oldin alohida aniq ruxsat olinadi.
- Real footage kalibrlash, audio/beat/speech/face/motion/semantic metrikalari va render perceptual quality hozircha bajarilmagan.

### Test dalillari
- tests/unit/test_evaluation.py: 16 passed.
- Selection edge cases, source hash mismatch, timeline diagnostics, profile track roles, linked audio alignment, LCS order similarity, cut timing tolerance/nearest matching, malformed boundary input va combined report synthetic test qilindi.
- To‘liq suite, Tcl/Tk muhiti talab qiladigan tests/unit/test_gui_window.py faylisiz: 725 passed (C7 blind-review storage qo‘shilgandan keyingi umumiy run).
- Ruff: ruff check src tests backend — PASS.
- Mypy: mypy src backend — 58 source files, no issues.
- GUI window test file bu run’da ataylab exclude qilindi; natija shu cheklov bilan talqin qilinadi.

### Keyingi bosqich
C7 — dataset manifest, blind-review rubric, review aggregation, ordered-shot va cut-timing metadata metrikalari tayyor. Keyingi ish profile-kesimidagi review hisobotini va synthetic review workflow’ni mustahkamlash; real footage/reference edit talab qilinadigan har qanday ish oldidan foydalanuvchidan alohida ruxsat so‘raladi.


## 24. B9 — Render presetlari va delivery QC (2026-11-14)

### Preset kontrakti
- src/wedding_editor/render/presets.py 5 preset beradi: H.264 fast preview (CRF 23), H.264 delivery (CRF 20), H.264 high quality (CRF 18), HEVC compact (CRF 22), ProRes 422 HQ master (profile 3).
- Delivery presetlari MP4/AAC 48 kHz stereo/yuv420p/Rec.709; ProRes master MOV/PCM 24-bit 48 kHz stereo/yuv422p10le.
- Pinned FFmpeg 9.0.2 encoder ro‘yxatida libx264, libx265, prores_ks, AAC va PCM s24le borligi verified handle orqali tasdiqlandi.
- RenderTarget creative profile’dan width, height va rational FPS oladi.
- build_video_filter() fit_pad (aspect saqlash + pad) va fill_crop (canvas to‘ldirish + crop) variantlarini beradi.
- build_encoder_args() faqat output-side FFmpeg argumentlarini tuzadi; FFmpeg’ni ishga tushirmaydi.

### QC acceptance
- Container, video codec, dimensions, FPS, frame count (±1 frame), duration (default ±0.5s), pixel format, Rec.709 color tags va audio stream/codec/48 kHz/stereo tekshiriladi.
- Hozirgi yuv420p/yuv422p10le presetlari uchun width/height juft bo‘lishi talab qilinadi.
- QC metadata-only; visual quality, audio loudness, true peak yoki decode-to-end tekshiruvi emas.

### Chegaralar
- Timeline renderer, concat/mix graph, subtitle burn-in, loudness normalization, hardware acceleration, render queue/progress/cancel/resume va perceptual QC hali implementatsiya qilinmagan.
- gui_media.py single-clip preview h264_preview presetiga ulandi; haqiqiy render hali ruxsat bilan sinovdan o‘tkazilishi kerak.
- Haqiqiy media renderi yoki Premiere sinovi bajarilmadi.

### Test dalillari
- tests/unit/test_render_presets.py: 16 passed; tests/unit/test_gui_preview_coverage_paths.py: 6 passed.
- Full suite: 742 passed; Tcl/Tk muhiti talab qiladigan test_gui_window.py exclude qilingan.
- Ruff src tests backend: PASS.
- Mypy src backend: 61 source files, no issues.

Keyingi texnik ish: V3 timeline renderer arxitekturasi va single-clip preview’ni B9 presetlariga ulash; haqiqiy media renderi alohida ruxsatdan keyin.

## 25. V3 Timeline Renderer Architecture (2026-11-14)

- Detailed design: docs/timeline-renderer-architecture.md.
- Execution pipeline separates pure planning from pinned FFmpeg process execution and post-render QC.
- V1 starts with MAIN_VIDEO hard cuts; dissolve, BROLL/OVERLAY and audio mixing are added only after synthetic graph tests.
- Unsupported transitions, TITLE text payload, unresolved LUT assets and unsupported speed changes fail closed.
- All timeline conversions use rational frame/sample timebases; source digests are checked before and after execution.
- No renderer implementation or real-media render has been performed.
