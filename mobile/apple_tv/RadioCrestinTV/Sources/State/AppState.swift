import Combine
import Foundation
import SwiftUI

/// Why a metadata sync was requested. Drives the choice between full
/// refresh, audio-aligned offset diff, and live-timeline diff. Listed in
/// priority order — when multiple reasons coalesce while a sync is in
/// flight, the lower raw value (= higher priority) wins, its work covering
/// theirs. `audioMetadataChanged` never coalesces (see `enqueueSync`).
/// Mirrors the Dart `SyncReason` enum in `station_data_service.dart`.
enum SyncReason: Int {
    case startup = 0
    case appResumed = 1
    case stationPlayed = 2
    case seekOffsetChanged = 3
    case audioMetadataChanged = 4
    case periodic = 5
}

/// The station lists behind the home screen's rows. Each keeps its own
/// on-screen order (see `StationOrder`); the category rows follow `all`.
enum StationList: Hashable, CaseIterable {
    /// Every station, ranked by the chosen sort ("Pentru tine" and the
    /// others). No row of its own: the rows show it by category.
    case all
    case favorites
    /// Every station in the phone's "Pentru tine" order, whatever the
    /// chosen sort: the row of that name.
    case forYou
}

/// App-wide state, scoped to the lifetime of the SwiftUI App. Holds the
/// station list (loaded from the REST `/stations` endpoint, and at launch
/// from the last catalog saved, see `StationCatalogCache`), favorites
/// (persisted in UserDefaults), recents (also persisted), and the
/// current selection driving Now Playing.
///
/// Owns the **unified metadata sync engine**: a single `enqueueSync(reason)`
/// entry point coalesces every refresh trigger (startup, app-resume,
/// station-play, seek-offset, audio-metadata, periodic). A 60s wall-clock
/// tick (15 s while a direct stream plays) keeps the visible station list
/// fresh; HLS DATERANGE events drive
/// out-of-cycle audio-aligned diffs for the playing station; full refresh
/// fires on play / resume / seek-offset / 10-min window. Mirrors the
/// Flutter `StationDataService` contract.
///
/// Keeping a single observable holder avoids passing 4-5 bindings down
/// the view tree.
@MainActor
final class AppState: ObservableObject {
    // MARK: - Inputs
    private let repository: StationRepository
    private let defaults: UserDefaults
    private let catalogCache: StationCatalogCache

    /// Reports that the listener moved from one station (nil: none) to
    /// another.
    typealias ListeningReporter = @MainActor (_ from: Station?, _ to: Station) -> Void
    private let reportListening: ListeningReporter

    // MARK: - Published state
    /// Every station of the catalog, hidden ones too: what the metadata
    /// syncs keep fresh. The screens list `shownStations`.
    @Published private(set) var stations: [Station] = []

    /// Which stations the listener has the app show (Settings' "Posturi
    /// afișate"). Every list derives from `shownStations`, so a hidden
    /// station leaves them all at once.
    @Published var stationFilter = StationFilter() {
        didSet {
            guard stationFilter != oldValue else { return }
            StationFilterStore(defaults: defaults).save(stationFilter)
            refreshListOrders()
        }
    }

    /// How the home screen lays out its rows and which categories it shows
    /// (Settings' "Aranjare" and "Categorii"), applied after
    /// `stationFilter` in `homeShelves`: the listener's, or else the
    /// defaults from PostHog.
    @Published var homeDisplay = HomeDisplay() {
        didSet {
            guard homeDisplay != oldValue, !appliesDefaults else { return }
            HomeDisplayStore(defaults: defaults).save(homeDisplay)
        }
    }

    /// The stations the listener has the app show (see `StationFilter`).
    /// The station that plays keeps playing when it gets hidden; only the
    /// lists, and stepping through them, leave it out.
    var shownStations: [Station] {
        stationFilter.apply(stations)
    }

    /// The catalog's categories ("Copii", "Muzica"…), as the API sent
    /// them. The home screen shows one row for each (see `HomeShelves`).
    @Published private(set) var stationGroups: [StationGroup] = []
    /// A full refresh is under way while there is no station to show yet:
    /// the loading screen.
    @Published private(set) var isLoading = false
    /// Why the catalog failed to load, in words for the listener (see
    /// `loadErrorMessage(for:)`). Shown only while there is no catalog.
    @Published private(set) var loadError: String?

    /// What the API said the last time it answered with its maintenance
    /// notice (`MaintenanceNotice`); nil once it answers normally again.
    /// Meanwhile the screens show the app's maintenance notice
    /// (`MaintenanceBanner`), the stations play from the catalog saved
    /// last on their own streams (`PlaybackCoordinator` leaves HLS out),
    /// and nothing that needs the API shows: the screens get every
    /// station `withoutLiveData`. The syncs keep asking, a
    /// minute apart, and the first normal answer brings it all back.
    @Published private(set) var maintenance: MaintenanceNotice?

    @Published private(set) var favorites = FavoriteList()
    @Published private(set) var recentSlugs: [String] = []
    @Published private(set) var playCounts: [String: Int] = [:]
    /// The listener's order, or else the default from PostHog.
    @Published var sortOption = StationSort.flagDefault.builtIn {
        didSet {
            if !appliesDefaults { defaults.set(sortOption.rawValue, forKey: Keys.sort) }
            refreshOrder(of: .all)
        }
    }

    /// How far behind live radio plays ("Încărcare în avans"): the
    /// listener's choice, or else the default from PostHog. The player
    /// follows it through `PlaybackCoordinator`.
    @Published var seekMode: SeekMode = .default {
        didSet {
            if !appliesDefaults { defaults.set(seekMode.rawValue, forKey: Keys.seekMode) }
        }
    }

    /// While the defaults are applied: they are not the listener's choices.
    private var appliesDefaults = false
    private var defaultsWatch: AnyCancellable?

    @Published var currentStation: Station? {
        didSet { HeardSongCategories.shared.update(from: currentStation) }
    }
    let songHistory = SongHistoryStore()

    /// True while the listener has the current station paused. Set by
    /// `PlaybackCoordinator` only when a pause or a resume changes it, so
    /// the rows that mark the current station redraw for that alone.
    @Published var isPlaybackPaused = false

    /// True while the current station's audio is on its way: from a
    /// tune-in until it plays, and while the engine brings a stream back.
    /// Set by `PlaybackCoordinator`, like `isPlaybackPaused`. The home
    /// screen, where a station now starts without Now Playing opening,
    /// says "SE CONECTEAZĂ" meanwhile.
    @Published var isPlaybackConnecting = false

    // MARK: - On-screen order

    /// The order each list was last ranked in. A list without an entry
    /// (before the first catalog load) shows its live ranking.
    @Published private(set) var listOrders: [StationList: StationOrder] = [:]

    /// Station ids of the home screen as it showed when the current
    /// station's card was pressed (`homeOrder`). "Postul anterior /
    /// următor" and the remote's previous / next track walk it, so
    /// stepping never chases a list that re-ranks itself after each play.
    private var browsingOrder: [Int] = []

    /// Set once the session's first catalog is on screen: the one saved
    /// by the last launch, or else the first that loads. That is the
    /// first boundary at which the list orders are fixed.
    private var hasLoadedCatalog = false

    // MARK: - Private stations

    /// Last successfully fetched private stations for this device. The
    /// public `/stations` and `/stations-metadata` endpoints do not cover
    /// them, so this payload is both their catalog entry AND their only
    /// `now_playing`/`uptime`/listeners source. Kept across transient
    /// fetch failures so private stations never flicker out of the list,
    /// and persisted to UserDefaults so the next launch renders them
    /// instantly before any network round-trip.
    private var privateStations: [Station] = []

    /// Ids of catalog entries that came from the private endpoint. There
    /// is no wire flag — membership is tracked by fetch source. Drives
    /// the pinned-first ordering in `sortedStations`.
    private(set) var privateStationIds: Set<Int> = []

    /// True once this session learned the device has no private stations
    /// (confirmed-empty response) or the endpoint isn't deployed (404) —
    /// periodic ticks then skip the fetch so we don't reload a known-empty
    /// answer all session. Launch and app-resume always recheck.
    private var privateFetchDisabled = false

    // MARK: - Live playlist

    /// The items the live playlist sync fetched last, from
    /// `/station-playlist`, whose answer is at most 5 s old.
    private struct LivePlaylist {
        let stationId: Int
        let items: [PlaylistItem]
        let fetchedAt: Date
    }
    private var livePlaylist: LivePlaylist?

    /// How long the live list stands over the catalog's. The catalog and
    /// the private payload are cached for up to a minute each, so a list
    /// fetched since may be newer than theirs; once the sync has stopped
    /// that long, theirs is the newer one.
    static let livePlaylistLifetime: TimeInterval = 120

    // MARK: - Audio sync hooks (set by RootView after AudioPlayer init)

    /// Returns the 10s-aligned PROGRAM-DATE-TIME of the audio currently
    /// being heard, or nil if not playing HLS / playlist not yet parsed.
    var hlsPlaybackTimestampProvider: (() -> Int?)?

    /// Returns where on the broadcast timeline the listener of the current
    /// station's HLS stream is: the playhead's PROGRAM-DATE-TIME; paused,
    /// where it was paused; while it connects again, as far behind live as
    /// it was last heard. Nil until that is known. Decides which songs the
    /// listener has reached.
    var hlsHeardDateProvider: (() -> Date?)?

    /// True while the current station's song follows its HLS audio: its
    /// live stream, playing, connecting or paused, is radio HLS.
    var followsHlsAudioProvider: (() -> Bool)?

    /// True when the currently playing stream is HLS. Used as a fallback
    /// trigger to fetch an offset metadata payload even when the precise
    /// HLS timestamp isn't yet available.
    var isPlayingHlsProvider: (() -> Bool)?

    /// True while the current station's audio plays (not connecting,
    /// paused or failed).
    var isPlayingProvider: (() -> Bool)?

    /// Where the listener paused the current station's direct stream
    /// (MP3/AAC), kept until a stream of the station plays again: a
    /// resume still connecting has not been heard. Nil for HLS. Heard
    /// live, its song stopped there with the audio.
    var directStreamPausedAtProvider: (() -> Date?)?

    /// Where the current station's audio stopped, while nothing has been
    /// heard since: paused, or a resume or retry still connecting. Nil
    /// while a stream plays.
    var audioStoppedAtProvider: (() -> Date?)?

    // MARK: - Sync engine state

    /// Periodic 60s safety-net loop. Audio events drive the playing
    /// station's now-playing; this tick keeps the rest of the list fresh.
    private var periodicTask: Task<Void, Never>?

    /// Mutex over the sync pipeline. All paths funnel through
    /// `enqueueSync`, so a single in-flight call is enough — overlapping
    /// triggers coalesce into [pendingReason]. Readable for tests.
    private(set) var isSyncing: Bool = false

    /// Highest-priority reason queued while a sync is in flight. Drained on
    /// completion of the current sync. `nil` means nothing pending.
    private var pendingReason: SyncReason?

    /// An audio event came while a sync was in flight. Kept apart from
    /// `pendingReason`: no other sync fetches the song at the audio's
    /// moment, so coalescing it into one dropped it.
    private var isAudioEventPending = false

    /// Live-timeline cursor (Unix seconds, 10s-rounded). Sent as
    /// `changes_from_timestamp` on the next live diff.
    private var lastFetchTimestamp: Int = 0

    /// Offset-timeline cursor — stores the timestamp value sent on the
    /// last offset request, not wall-clock now, so it matches the server's
    /// cache key. Reset to 0 whenever the offset frame of reference may
    /// have shifted (full refresh, error recovery, init).
    private var lastOffsetFetchTimestamp: Int = 0

    /// When the last full refresh happened. Promotes the next periodic
    /// tick to full once 10 minutes have elapsed. Internal so tests can
    /// age it.
    var lastFullRefresh: Date?

    /// Last time the audio layer reported a metadata change (DATERANGE,
    /// timed metadata) whose fetch the API answered. Used by the periodic
    /// safety net.
    private var lastAudioEventTime: Date?

    /// Stations whose song history is being fetched, so a second tune-in
    /// or a sync meanwhile does not ask again.
    private var songHistoryRequests: Set<String> = []

    /// Stations whose song history fetch went unanswered (the API out of
    /// reach), asked for again with each sync while the station plays.
    private var unansweredSongHistory: Set<String> = []

    /// Stations whose last song history fetch failed, answered or not. A
    /// tune-in to the station beside one does not ask again, which sent
    /// a request with every previous / next to an API already failing; a
    /// tune-in to the station itself does.
    private var failedSongHistory: Set<String> = []

    /// The play the listener tuned in to: the song the current station's
    /// card showed at the press, by its start. The station keeps showing
    /// it while its audio, minutes behind live, is still in the song
    /// before (`StationMetadataMerge.audibleSong`). Kept past that
    /// moment: an audio that turns out a few seconds further behind than
    /// assumed must not take the song back.
    private var tunedInPlay: (stationId: Int, startedAt: Date)?

    /// The live song last added to each station's history
    /// (`recordLiveSongs`), so a merge records only the songs that changed.
    private var recordedLiveSongs: [Int: NowPlaying] = [:]

    /// Each station's newest live song, from the catalog and every live
    /// payload. A live diff names a station only in the minute or two
    /// after its song changed, before an HLS listener two or five minutes
    /// behind live has reached that song; kept here, the song still shows
    /// once the audio gets there, when no fetch at the audio's moment
    /// brought it (`StationMetadataMerge.audibleSong`).
    private var latestLiveSongs: [Int: NowPlaying] = [:]

    /// The listening timeline: each station's song at the moment a tune-in
    /// to it is heard, `assumedHlsLag` behind live, as of
    /// `listeningTimestamp`. The cards of the radio stations heard over
    /// HLS show it, so a station shows the song tapping it plays, and the
    /// tune-in starts with that song (`tunedInPlay`). The live song ran up
    /// to the buffer (2 or 5 minutes) ahead of the audio.
    private var listeningSongs: [Int: NowPlaying] = [:]

    /// The 10 s-rounded moment `listeningSongs` describe; 0 before the
    /// first fetch. The next one is a diff from it.
    private var listeningTimestamp: Int = 0

    /// Fixed cadence for the periodic safety-net poll.
    private static let periodicInterval: TimeInterval = 60

    /// The poll's cadence while a direct stream (MP3, AAC) plays: heard
    /// live, its song changes come only with the poll, and at 60 s the
    /// title ran up to a minute late.
    private static let directStreamInterval: TimeInterval = 15

    /// 10-min full-refresh window.
    private static let fullRefreshInterval: TimeInterval = 10 * 60

    /// If audio events have gone quiet this long, the next periodic tick
    /// adds an offset fetch as a safety net.
    private static let audioEventSafetyNet: TimeInterval = 5 * 60

    /// Where the live HLS playlist starts playback, before its end
    /// (`EXT-X-START:TIME-OFFSET=-18`).
    private static let liveStartBeforeEnd: TimeInterval = 18

    /// How far a playlist's end trails real time at most: a 6 s segment
    /// and its publication, which took up to 9 s on one station (133 s
    /// behind live measured in the 2 minute mode).
    private static let playlistEndDelay: TimeInterval = 15

    /// How much less than `assumedHlsLag` HLS audio can be behind live: a
    /// playlist's end may not trail real time at all, and playback can
    /// start up to a 6 s segment after its start point (116 s measured in
    /// the 2 minute mode).
    private static let assumedHlsLagSpread: TimeInterval = playlistEndDelay + 6

    /// Maximum gap (seconds) between consecutive offset-fetch timestamps
    /// before the differential is dropped. Guards against stale cursors after
    /// long pauses, app backgrounding, or shifts between the synthetic offset
    /// and the precise PROGRAM-DATE-TIME source.
    private static let maxOffsetDiffGapSeconds: Int = 60

    /// `reportListening`: PostHog's listening events in the app. Tests pass
    /// one that reports nowhere, so they can pick stations: the test host
    /// app is set up with the production analytics project.
    init(
        repository: StationRepository = StationRepository(),
        defaults: UserDefaults = .standard,
        catalogCache: StationCatalogCache = .app,
        reportListening: @escaping ListeningReporter = AppState.reportToAnalytics
    ) {
        self.repository = repository
        self.defaults = defaults
        self.catalogCache = catalogCache
        self.reportListening = reportListening
        self.favorites = FavoriteList(
            defaults.stringArray(forKey: Keys.favorites) ?? []
        )
        self.recentSlugs = defaults.stringArray(forKey: Keys.recents) ?? []
        self.stationFilter = StationFilterStore(defaults: defaults).load()
        // Not by assignment: here it goes through `didSet`, which would
        // store the defaults as the listener's choices.
        followDefaults()
        if let raw = defaults.dictionary(forKey: Keys.playCounts) as? [String: Int] {
            self.playCounts = raw
        }
        // Bootstrap private stations from the persisted copy so an
        // allowlisted device sees them immediately, before any network,
        // without the songs they had then (see `Station.withoutSong`).
        // The startup full refresh replaces them with the live answer.
        if let data = defaults.data(forKey: Keys.privateStations),
           let cached = try? JSONDecoder().decode([Station].self, from: data),
           !cached.isEmpty {
            self.privateStations = cached.map(\.withoutSong)
            self.stations = withPrivate([])
        }
        // The last catalog, so the home screen shows at once and stays
        // usable while the API is down. The startup full refresh replaces
        // it.
        if let catalog = catalogCache.load() {
            stationGroups = catalog.groups
            stations = withPrivate(catalog.stations)
            firstCatalogShown()
        }
        defaultsWatch = SettingDefaults.onChange(in: defaults) { [weak self] in
            self?.followDefaults()
        }
    }

    deinit {
        periodicTask?.cancel()
    }

    /// Settings' "Valori implicite": "Încărcare în avans" goes back to its
    /// default; the favorites, the stations shown, the layout and the
    /// categories stay.
    func resetToDefaults() {
        defaults.removeObject(forKey: Keys.seekMode)
        followDefaults()
    }

    /// The defaults from PostHog where the listener chose nothing: how far
    /// behind live radio plays, the order, the layout and the categories.
    private func followDefaults() {
        appliesDefaults = true
        defer { appliesDefaults = false }
        let seekMode = SeekMode.flagDefault.value(storedAt: Keys.seekMode, in: defaults)
        if seekMode != self.seekMode { self.seekMode = seekMode }
        let sortOption = StationSort.flagDefault.value(storedAt: Keys.sort, in: defaults)
        if sortOption != self.sortOption { self.sortOption = sortOption }
        homeDisplay = HomeDisplayStore(defaults: defaults).load()
    }

    // MARK: - Public API — every refresh path funnels through enqueueSync.

    /// Initial bootstrap. Public so the retry button and pull-to-refresh
    /// can re-issue a full refresh on demand.
    func loadStations() async {
        await enqueueSync(.startup)
    }

    /// Forces an out-of-cycle audio-aligned metadata fetch, so the song
    /// shown is the one the listener hears. The audio engine asks for it
    /// whenever a live item's audio starts (a tune-in, a resume, a
    /// recovery, the fallback to another stream) and whenever the audio
    /// reaches a song change its HLS playlist announced.
    func refreshMetadataNow() async {
        await enqueueSync(.audioMetadataChanged)
    }

    /// Single entry point for every refresh. Coalesces overlapping
    /// triggers and runs them in priority order so concurrent callers
    /// can fire and forget.
    func enqueueSync(_ reason: SyncReason) async {
        if isSyncing {
            queue(reason)
            return
        }
        isSyncing = true
        defer { isSyncing = false }
        var next: SyncReason? = reason
        while let current = next {
            await executeSync(current)
            next = dequeue()
        }
    }

    /// Holds `reason` until the sync in flight is done. Reasons coalesce
    /// into the highest-priority one, whose work covers theirs — except an
    /// audio event: no other sync fetches the song at the audio's moment,
    /// so it waits apart and is never dropped.
    private func queue(_ reason: SyncReason) {
        if reason == .audioMetadataChanged {
            isAudioEventPending = true
        } else if pendingReason.map({ reason.rawValue < $0.rawValue }) ?? true {
            pendingReason = reason
        }
        logSync("queue: \(reason) (pending after current sync)")
    }

    /// The next sync to run. A pending audio event goes first: it brings
    /// the song in the listener's ears, in one small request.
    private func dequeue() -> SyncReason? {
        if isAudioEventPending {
            isAudioEventPending = false
            return .audioMetadataChanged
        }
        let reason = pendingReason
        pendingReason = nil
        return reason
    }

    /// Begin (or resume) the 60s safety-net loop, every 15 s while a
    /// direct stream plays. Idempotent.
    func startPeriodicLoop() {
        guard periodicTask == nil else { return }
        logSync("Resuming periodic sync (every \(Int(Self.periodicInterval))s)")
        periodicTask = Task { [weak self] in
            // Wakes at the direct stream's cadence, so a fallback to MP3
            // is followed within 15 s rather than after the minute.
            var wakes = 0
            while !Task.isCancelled {
                try? await Task.sleep(
                    for: .seconds(Self.directStreamInterval),
                    tolerance: .seconds(1)
                )
                guard !Task.isCancelled, let self else { break }
                wakes += 1
                guard Self.isPeriodicSyncDue(
                    afterWakes: wakes,
                    playingDirectStream: self.isPlayingDirectStream,
                    underMaintenance: self.maintenance != nil
                ) else { continue }
                wakes = 0
                await self.enqueueSync(.periodic)
            }
        }
    }

    /// Whether the periodic loop syncs after `wakes` wakes of
    /// `directStreamInterval` since its last sync. Under maintenance no
    /// song shows, so a direct stream's quicker cadence has nothing to
    /// follow: the loop only checks, once a minute, whether it is over.
    static func isPeriodicSyncDue(
        afterWakes wakes: Int,
        playingDirectStream: Bool,
        underMaintenance: Bool = false
    ) -> Bool {
        (playingDirectStream && !underMaintenance)
            || Double(wakes) * directStreamInterval >= periodicInterval
    }

    /// True while the current radio station plays a direct stream, heard
    /// live: its song changes reach the app only with the poll.
    var isPlayingDirectStream: Bool {
        currentStation?.kind == .radio
            && isPlayingProvider?() == true
            && followsHlsAudioProvider?() == false
    }

    func stopPeriodicLoop() {
        periodicTask?.cancel()
        periodicTask = nil
    }

    // MARK: - Sync engine internals

    /// Dispatches a single sync iteration by reason kind (full vs offset
    /// diff vs live diff). A periodic tick becomes a full refresh once the
    /// 10-min window has elapsed. An audio event never does: a full refresh
    /// asks about the live timeline only, so the song the audio just
    /// reached waited for the next change and the title stayed a song
    /// behind. The tick runs the refresh that is due within a minute.
    private func executeSync(_ reason: SyncReason) async {
        switch reason {
        case .startup, .appResumed, .stationPlayed, .seekOffsetChanged:
            await doFullRefresh(reason: reason, promoted: false)
        case .audioMetadataChanged:
            await doAudioDiff()
        case .periodic:
            if isFullRefreshDue {
                await doFullRefresh(reason: reason, promoted: true)
            } else {
                await doPeriodicDiff()
            }
        }
    }

    /// True once 10 minutes have passed since the last full refresh, or
    /// none has succeeded yet.
    private var isFullRefreshDue: Bool {
        lastFullRefresh.map {
            Date().timeIntervalSince($0) >= Self.fullRefreshInterval
        } ?? true
    }

    /// Full refresh: GraphQL stations + live metadata, merged in one shot.
    /// Resets the offset cursor — the next audio event will repopulate it.
    /// The catalog is saved for the next launch (`StationCatalogCache`).
    private func doFullRefresh(reason: SyncReason, promoted: Bool) async {
        logSync("full refresh: \(reason)\(promoted ? " (promoted: 10-min window)" : "")")
        // Only a screen with no station to show waits for it (`RootView`):
        // set on every refresh, it drew every screen twice per tune-in.
        let isFirstLoad = stations.isEmpty
        if isFirstLoad { isLoading = true }
        defer { if isFirstLoad { isLoading = false } }
        do {
            let liveTs = roundedTimestamp()
            async let catalogResult = repository.fetchCatalog(timestamp: liveTs)
            async let liveMetaResult = repository.fetchMetadata(timestamp: liveTs)
            async let privateRefresh: Void = refreshPrivateStations(
                reason: reason
            )
            async let listening: Void = syncListeningTimeline(full: true)

            let fresh = try await catalogResult
            let live = (try? await liveMetaResult) ?? [:]
            await privateRefresh
            await listening
            rememberLiveSongs(of: fresh.stations)

            stations = mergeMetadata(
                into: withPrivate(fresh.stations), live: live, offset: nil
            )
            // Only when they changed: a refresh that brings the same
            // categories does not redraw the rows for them.
            if stationGroups != fresh.groups {
                stationGroups = fresh.groups
            }
            lastFetchTimestamp = liveTs
            lastOffsetFetchTimestamp = 0
            lastFullRefresh = Date()
            loadError = nil
            apiAnswered()

            refreshCurrentStation()
            recordLiveSongs()
            recordShownSong()
            loadMissingSongHistory()
            firstCatalogShown()
            startPeriodicLoop()
            await catalogCache.save(fresh)
        } catch {
            loadError = Self.loadErrorMessage(for: error)
            apiFailed(error, context: "full_refresh")
            showBundledCatalogIfNoneShows()
            // With stations on screen (the catalog the last launch saved)
            // the app stays usable, so it keeps trying in the background:
            // the catalog and the songs come back by themselves with the
            // API. So it does under maintenance with none: the stations
            // come back by themselves when it ends.
            if !stations.isEmpty || maintenance != nil {
                startPeriodicLoop()
            }
        }
    }

    /// What the error screen tells the listener when the catalog cannot
    /// load. The error's own text was English and technical ("HTTP 404
    /// from API", "The request timed out."); analytics still gets the
    /// error itself.
    static func loadErrorMessage(for error: Error) -> String {
        if let notice = APIError.maintenanceNotice(of: error) {
            return notice.text
        }
        if let urlError = error as? URLError,
           offlineErrorCodes.contains(urlError.code) {
            return "Apple TV nu se poate conecta la internet. "
                + "Verifică rețeaua și încearcă din nou."
        }
        return "Serverul nu răspunde. "
            + "Încearcă din nou peste puțin timp."
    }

    /// Failures that mean the device cannot reach the internet, as
    /// opposed to an API that fails or does not answer.
    private static let offlineErrorCodes: Set<URLError.Code> = [
        .notConnectedToInternet, .networkConnectionLost,
        .cannotFindHost, .dnsLookupFailed, .dataNotAllowed,
    ]

    /// The catalog the app ships, when the API did not answer and no
    /// catalog was saved (a first launch during a maintenance, a purged
    /// cache): the stations play from their own streams meanwhile. Never
    /// saved over the cache; the first catalog the API sends replaces it.
    /// The rows keep no fixed order until then: ranked without listeners
    /// or reviews, it would hold until the app went to the background.
    private func showBundledCatalogIfNoneShows() {
        guard stations.isEmpty, let bundled = catalogCache.loadBundled()
        else { return }
        logSync("showing the bundled catalog")
        stationGroups = bundled.groups
        stations = withPrivate(bundled.stations)
    }

    /// Runs once, when the session's first catalog is on screen: the
    /// favorites of an old save take the order they were shown in, and
    /// the lists get their first ranking.
    private func firstCatalogShown() {
        guard !hasLoadedCatalog else { return }
        hasLoadedCatalog = true
        keepShownFavoriteOrder()
        refreshListOrders()
    }

    /// Audio-event diff: fetch metadata at the audio's timestamp so the
    /// playing station's now_playing matches what the user actually hears.
    /// Single request — no live fetch.
    ///
    /// No settle delay before it: the triggers come when the audio reaches
    /// a song change (18–30 s after it happened live, long after the
    /// backend ingested it) or seconds after a tune-in, never at the live
    /// moment of a change.
    private func doAudioDiff() async {
        guard !stations.isEmpty else { return }
        lastAudioEventTime = Date()
        let askedFor = currentStation?.id

        // Without the audio's PROGRAM-DATE-TIME (a direct/MP3 stream, or
        // HLS before its playlist is parsed) the fetch is at wall clock,
        // so its answer is a live payload, not an audio-aligned one.
        let hlsTs = hlsPlaybackTimestampProvider?()
        let audioTs = hlsTs ?? roundedTimestamp()

        // A direct stream asks for the whole live timeline: heard live
        // from its start, it shows the station's live song even when that
        // has not changed since the last fetch, which a diff leaves out.
        // A diff from a fetch made while it was paused kept the song heard
        // before the pause on screen after the resume.
        let canDiff = hlsTs != nil &&
            lastOffsetFetchTimestamp > 0 &&
            audioTs > lastOffsetFetchTimestamp &&
            (audioTs - lastOffsetFetchTimestamp) <= Self.maxOffsetDiffGapSeconds
        let changesFrom: Int? = canDiff ? lastOffsetFetchTimestamp : nil

        let result: [Int: StationMetadata]
        do {
            result = try await repository.fetchMetadata(
                timestamp: audioTs,
                changesFromTimestamp: changesFrom
            )
        } catch {
            apiFailed(error, context: nil)
            // The song the audio just reached is still unknown (the API out
            // of reach at the change): the safety net of the next periodic
            // tick asks for the audio's moment again. A direct stream that
            // just started is heard live: the next tick fetches the whole
            // live timeline, as its diff leaves out a station whose live
            // song has not changed since the last one.
            lastAudioEventTime = nil
            if hlsTs == nil { lastFetchTimestamp = 0 }
            return
        }
        // Asked for the audio of the station current then: one tuned in
        // meanwhile is heard at another moment, and taking the answer as
        // its own showed a song from that other moment, then the right one.
        guard currentStation?.id == askedFor else { return }
        lastOffsetFetchTimestamp = audioTs
        apiAnswered()

        if !result.isEmpty {
            if hlsTs != nil {
                applyMerge(live: nil, offset: result)
            } else {
                applyMerge(live: result, offset: nil)
            }
        }
    }

    /// The API answered a sync: a history it left unanswered may be asked
    /// for again as the station beside it is tuned in to, and a
    /// maintenance is over.
    private func apiAnswered() {
        failedSongHistory.subtract(unansweredSongHistory)
        setMaintenance(nil)
    }

    /// A sync failed with `error`: its maintenance answer starts (or
    /// keeps) the maintenance; any other failure, an outage the app rides
    /// out as before, goes to analytics under `context`. A maintenance
    /// answer does not: every Apple TV would report it each minute.
    private func apiFailed(_ error: Error, context: String?) {
        if let notice = APIError.maintenanceNotice(of: error) {
            setMaintenance(notice)
        } else if let context {
            Analytics.captureError(error, context: context)
        }
    }

    /// Starts, updates or ends the maintenance. The current station is
    /// shown again as the screens get it, without or with its live data.
    private func setMaintenance(_ notice: MaintenanceNotice?) {
        guard maintenance != notice else { return }
        logSync(notice == nil ? "maintenance over" : "API under maintenance")
        maintenance = notice
        refreshCurrentStation()
    }

    /// `station` as the screens show it: without its live data under
    /// maintenance (`Station.withoutLiveData`), as it is otherwise. The
    /// list itself keeps that data, so the rows keep their ranking.
    func presented(_ station: Station) -> Station {
        maintenance == nil ? station : station.withoutLiveData
    }

    /// 60s safety-net diff: refreshes the visible station list at the live
    /// timeline. When audio events have gone quiet for [audioEventSafetyNet],
    /// also includes an offset fetch so the player UI doesn't sit stale.
    private func doPeriodicDiff() async {
        guard !stations.isEmpty else { return }

        let liveTs = roundedTimestamp()
        let hlsActive = isPlayingHlsProvider?() ?? false
        let audioStale = lastAudioEventTime.map {
            Date().timeIntervalSince($0) > Self.audioEventSafetyNet
        } ?? true
        let wantOffsetSafetyNet = hlsActive && audioStale

        let offsetTs = wantOffsetSafetyNet
            ? hlsPlaybackTimestampProvider?() ?? liveTs
            : liveTs
        let fetchOffset = wantOffsetSafetyNet && offsetTs != liveTs

        let canDiffLive = lastFetchTimestamp > 0
        let canDiffOffset = fetchOffset &&
            lastOffsetFetchTimestamp > 0 &&
            offsetTs > lastOffsetFetchTimestamp &&
            (offsetTs - lastOffsetFetchTimestamp) <= Self.maxOffsetDiffGapSeconds

        do {
            async let liveResult = repository.fetchMetadata(
                timestamp: liveTs,
                changesFromTimestamp: canDiffLive ? lastFetchTimestamp : nil
            )
            async let offsetResult: [Int: StationMetadata]? = {
                guard fetchOffset else { return nil }
                return try? await repository.fetchMetadata(
                    timestamp: offsetTs,
                    changesFromTimestamp: canDiffOffset ? lastOffsetFetchTimestamp : nil
                )
            }()
            // Private stations aren't in /stations-metadata — their
            // now_playing/uptime/listeners ride on the private payload,
            // so the 60s tick doubles as their metadata refresh (skipped
            // for the session once the device is known to have none).
            async let privateRefresh: Void = refreshPrivateStations(
                reason: .periodic
            )
            async let listening: Void = syncListeningTimeline(full: false)

            let live = try await liveResult
            let offset = await offsetResult
            await privateRefresh
            await listening

            lastFetchTimestamp = liveTs
            apiAnswered()
            // Only an answer moves the offset cursor: the next diff from a
            // moment the API never answered for would leave out what
            // changed before it.
            if fetchOffset, offset != nil { lastOffsetFetchTimestamp = offsetTs }

            applyMerge(live: live, offset: offset)
            loadMissingSongHistory()
        } catch {
            apiFailed(error, context: "periodic_sync")
        }
    }

    /// Moves the listening timeline to `assumedHlsLag` behind now: a diff
    /// from its last moment, or the whole list when `full`, before the
    /// first fetch, or when the moment moved back (a longer buffer was
    /// chosen). A failed fetch keeps the rows it had.
    private func syncListeningTimeline(full: Bool) async {
        let timestamp = roundedTimestamp(
            at: Date().addingTimeInterval(-assumedHlsLag)
        )
        let canDiff = !full && listeningTimestamp > 0
            && listeningTimestamp <= timestamp
        guard let fetched = try? await repository.fetchMetadata(
            timestamp: timestamp,
            changesFromTimestamp: canDiff ? listeningTimestamp : nil
        ) else { return }
        var songs = canDiff ? listeningSongs : [:]
        for (id, metadata) in fetched {
            songs[id] = metadata.now_playing.map {
                NowPlaying(id: 0, timestamp: $0.timestamp, song: $0.song,
                           recordingStartedAt: $0.recording_started_at,
                           recordingRate: $0.recording_rate)
            }
        }
        listeningSongs = songs
        listeningTimestamp = timestamp
    }

    /// The playing station's song history, when the fetch at its tune-in
    /// went unanswered (the API out of reach): asked for again with each
    /// sync the API answers, so "Melodii recente" fills in by itself.
    private func loadMissingSongHistory() {
        guard let slug = currentStation?.slug,
              unansweredSongHistory.contains(slug)
        else { return }
        Task { [weak self] in
            await self?.loadSongHistoryIfNeeded(for: slug)
        }
    }

    /// Merges fetched metadata into the in-memory station list. Either
    /// map may be nil when only one source was fetched. Per station, the
    /// `SongClock` decides which payload may set the song; the station
    /// list is published only if a user-visible field actually changed.
    ///
    /// The catalog is first rebuilt against the current private-station
    /// cache: `/stations-metadata` never covers private stations, so
    /// their fresh `now_playing`/`uptime`/listeners arrive on the private
    /// payload itself. Runs even when both metadata maps are empty —
    /// a private-only change must still land.
    private func applyMerge(live: [Int: StationMetadata]?, offset: [Int: StationMetadata]?) {
        let oldPrivateIds = privateStationIds
        let publicPart = stations.filter { !oldPrivateIds.contains($0.id) }
        let base = withPrivate(publicPart)

        let merged = mergeMetadata(into: base, live: live ?? [:], offset: offset)
        if hasMeaningfulChanges(old: stations, new: merged) {
            stations = merged
            refreshCurrentStation()
            recordLiveSongs()
        }
        recordShownSong()
    }

    /// Adds every other station's live song to its history as it comes,
    /// so a tune-in to it lists the songs it played meanwhile at once,
    /// under the one its card shows, before the API's history of it
    /// comes; and past that song, its plays tell which one the audio,
    /// minutes behind live, is in.
    private func recordLiveSongs() {
        for station in stations where station.id != currentStation?.id {
            guard let nowPlaying = station.nowPlaying,
                  recordedLiveSongs[station.id] != nowPlaying,
                  let startedAt = station.songStartDate
            else { continue }
            recordedLiveSongs[station.id] = nowPlaying
            songHistory.record(
                songTitle: station.songTitle,
                artist: station.songArtist,
                songId: nowPlaying.song?.id ?? 0,
                startedAt: startedAt,
                thumbnailUrl: station.songThumbnailUrl,
                hasLyrics: station.songHasLyrics,
                categories: station.songCategories,
                youtubeUrl: station.songYoutubeUrl,
                for: station.slug
            )
        }
    }

    /// Re-reads `currentStation` from the freshly merged list so Now
    /// Playing and the system's Now Playing show its new values.
    private func refreshCurrentStation() {
        guard let current = currentStation,
              let updated = stations.first(where: { $0.id == current.id })
        else { return }
        currentStation = presented(updated)
    }

    /// Adds the song the playing station shows to its history — never a
    /// song from a payload the merge did not show. While its song follows
    /// its HLS audio, later plays stay hidden until the audio gets there,
    /// also while no song is known to be heard yet.
    private func recordShownSong() {
        guard let station = currentStation else { return }
        songHistory.record(
            songTitle: station.songTitle,
            artist: station.songArtist,
            songId: station.nowPlaying?.song?.id ?? 0,
            startedAt: station.songStartDate,
            thumbnailUrl: station.songThumbnailUrl,
            hasLyrics: station.songHasLyrics,
            categories: station.songCategories,
            youtubeUrl: station.songYoutubeUrl,
            heardAt: songClock(for: station).heardAt,
            for: station.slug
        )
    }

    private func logSync(_ message: String) {
        #if DEBUG
        print("AppState: \(message)")
        #endif
    }

    /// Single entry point for the private-stations fetch policy:
    ///
    /// * Launch (`.startup`) and `.appResumed` always fetch — they also
    ///   re-arm polling that a confirmed-empty answer disabled.
    /// * Other reasons (periodic 60s tick, promoted refreshes) fetch only
    ///   while polling is enabled.
    /// * Confirmed EMPTY → remember, disable polling for the session,
    ///   clear the persisted copy (the device was de-allowlisted).
    /// * Non-empty → cache in memory + UserDefaults (instant next-launch
    ///   render) and keep the 60s cadence — this payload is the private
    ///   stations' only metadata source.
    /// * 404 (endpoint not deployed yet) → keep the last known list but
    ///   stop polling this session so we don't hammer a dead endpoint.
    /// * Any other failure → keep the last known list, keep the cache,
    ///   keep polling; the next cycle retries.
    private func refreshPrivateStations(reason: SyncReason) async {
        let isLaunchOrResume = reason == .startup || reason == .appResumed
        guard isLaunchOrResume || !privateFetchDisabled else { return }
        do {
            let fetched = try await repository.fetchPrivateStations(
                deviceId: DeviceIdentity.deviceId
            )
            privateStations = fetched
            privateFetchDisabled = fetched.isEmpty
            if fetched.isEmpty {
                defaults.removeObject(forKey: Keys.privateStations)
            } else if let data = try? JSONEncoder().encode(fetched) {
                defaults.set(data, forKey: Keys.privateStations)
            }
        } catch APIError.http(404) {
            logSync("private stations: endpoint 404 — polling off this session")
            privateFetchDisabled = true
        } catch {
            logSync("private stations: fetch failed (kept last known list)")
        }
    }

    /// Appends the cached private stations to a public catalog, deduped
    /// by id — a station present in both is public and the public entry
    /// wins (its metadata flows through `/stations-metadata` normally).
    /// Recomputes `privateStationIds` as a side effect so the pinned
    /// ordering always matches the catalog it was derived from.
    /// The station whose playlist the live sync fetched keeps that list
    /// (`withLivePlaylist`).
    private func withPrivate(_ publicStations: [Station]) -> [Station] {
        let publicIds = Set(publicStations.map(\.id))
        let exclusives = privateStations.filter { !publicIds.contains($0.id) }
        privateStationIds = Set(exclusives.map(\.id))
        return (publicStations + exclusives).map(withLivePlaylist)
    }

    /// The live sync fetched a playlist station's items: its card and its
    /// page list them at once, YouTube clips included. Nothing else of the
    /// station changes, so nothing that plays is touched.
    func playlistFetched(_ items: [PlaylistItem], forStationId id: Int) {
        livePlaylist = LivePlaylist(stationId: id, items: items, fetchedAt: Date())
        guard let index = stations.firstIndex(where: { $0.id == id }),
              stations[index].playlistItems != items
        else { return }
        stations[index].playlistItems = items
        refreshCurrentStation()
    }

    /// `station` with the live sync's list, while that is the newer one.
    private func withLivePlaylist(_ station: Station) -> Station {
        guard let live = livePlaylist, live.stationId == station.id,
              Date().timeIntervalSince(live.fetchedAt) < Self.livePlaylistLifetime
        else { return station }
        var copy = station
        copy.playlistItems = live.items
        return copy
    }

    /// Merges each station with its payloads under its `SongClock`:
    /// the playing HLS station's song follows its audio, the other radio
    /// stations heard over HLS the moment a tune-in to them is heard at,
    /// the rest the live timeline; listeners and uptime always come from
    /// the live payload when there is one.
    private func mergeMetadata(
        into source: [Station],
        live: [Int: StationMetadata],
        offset: [Int: StationMetadata]?
    ) -> [Station] {
        rememberLiveSongs(in: live)
        return source.map { station in
            merged(
                station,
                live: live[station.id],
                offset: offset?[station.id],
                clock: songClock(for: station)
            )
        }
    }

    /// `station` merged with its payloads under `clock`. Only the audio
    /// clock needs the song on screen and the play the history knows the
    /// audio to be in: a full refresh rebuilds from the catalog, whose song
    /// is the live one, which the audio may not have reached.
    private func merged(
        _ station: Station,
        live: StationMetadata?,
        offset: StationMetadata?,
        clock: SongClock
    ) -> Station {
        if clock == .live, let listening = listeningSong(of: station) {
            var copy = StationMetadataMerge.merged(
                station, live: live, offset: nil, clock: .live
            )
            copy.nowPlaying = listening
            return copy.withoutStaleSong
        }
        var shown: NowPlaying?
        var heardPlay: NowPlaying?
        if case .audio(let heardAt, let uncertainty) = clock {
            shown = stations.first { $0.id == station.id }?.nowPlaying
            heardPlay = songHistory.play(
                heardAt: heardAt,
                uncertainty: uncertainty,
                for: station.slug
            )
            .map(NowPlaying.init(play:))
        }
        return StationMetadataMerge.merged(
            station,
            shown: shown,
            live: live,
            offset: offset,
            history: heardPlay,
            latestLive: latestLiveSongs[station.id],
            tunedInAt: tunedInPlay.flatMap {
                $0.stationId == station.id ? $0.startedAt : nil
            },
            clock: clock
        )
        .withoutStaleSong
    }

    /// The song a tune-in to `station` would be heard in, for a radio
    /// station heard over HLS that is not the one playing: the newer of its
    /// listening-timeline song and its live song once that started
    /// `assumedHlsLag` ago (the listening rows are up to a minute old).
    /// Nil for the playing station, a direct stream, TV and playlists, and
    /// before the listening timeline has the station: those show the live
    /// song.
    private func listeningSong(of station: Station) -> NowPlaying? {
        guard station.id != currentStation?.id,
              startsOnHls(station),
              let listening = listeningSongs[station.id]
        else { return nil }
        return StationMetadataMerge.audibleSong(
            shown: nil,
            catalog: nil,
            live: nil,
            offset: NowPlayingMetadata(
                timestamp: listening.timestamp,
                listeners: nil,
                song: listening.song,
                recording_started_at: listening.recordingStartedAt,
                recording_rate: listening.recordingRate
            ),
            latestLive: latestLiveSongs[station.id],
            heardAt: Date().addingTimeInterval(-assumedHlsLag)
        )
        .map {
            NowPlaying(
                id: station.nowPlaying?.id ?? 0,
                timestamp: $0.timestamp,
                song: $0.song,
                recordingStartedAt: $0.recordingStartedAt,
                recordingRate: $0.recordingRate
            )
        }
    }

    /// Keeps the catalog's songs, which are the live ones, as the
    /// stations' newest live songs.
    private func rememberLiveSongs(of catalog: [Station]) {
        for station in catalog {
            rememberLiveSong(station.nowPlaying, for: station.id)
        }
    }

    /// Keeps the songs of a live payload as the stations' newest live songs.
    private func rememberLiveSongs(in live: [Int: StationMetadata]) {
        for (id, metadata) in live {
            guard let song = metadata.now_playing else { continue }
            rememberLiveSong(
                NowPlaying(id: 0, timestamp: song.timestamp, song: song.song,
                           recordingStartedAt: song.recording_started_at,
                           recordingRate: song.recording_rate),
                for: id
            )
        }
    }

    /// `song` as the newest live song of station `id`, unless the one kept
    /// started later: a catalog copy a cache kept can be older.
    private func rememberLiveSong(_ song: NowPlaying?, for id: Int) {
        guard let song else { return }
        let start = { (play: NowPlaying?) in
            play?.timestamp.flatMap(SongTimestamp.date(from:))
        }
        if let kept = start(latestLiveSongs[id]),
           let new = start(song), kept > new {
            return
        }
        latestLiveSongs[id] = song
    }

    /// Which timeline may set this station's song: the audio's for the
    /// station whose radio HLS stream plays — connecting, paused and
    /// waiting to try again included — the live one for the rest. The
    /// audio is where the engine last heard it, or until it knows,
    /// `assumedHlsLag` behind live.
    ///
    /// A paused direct stream stopped where it was paused, heard live:
    /// following the live timeline, the next poll put a song the listener
    /// never heard on screen and in the system's Now Playing, as HLS did
    /// before. It plays live again from a resume.
    private func songClock(for station: Station) -> SongClock {
        guard station.id == currentStation?.id else { return .live }
        guard followsHlsAudioProvider?() ?? startsOnHls(station) else {
            return directStreamPausedAtProvider?()
                .map { .audio(heardAt: $0) } ?? .live
        }
        return hlsHeardDateProvider?().map { .audio(heardAt: $0) }
            ?? assumedAudioClock
    }

    /// The clock of `station` as the listener tunes in to it, before the
    /// engine plays it: a radio station that starts on HLS follows its
    /// audio, assumed `assumedHlsLag` behind live.
    private func tuneInClock(for station: Station) -> SongClock {
        startsOnHls(station) ? assumedAudioClock : .live
    }

    /// Whether `station` starts on radio HLS, which the engine plays
    /// behind live; under maintenance it starts on another stream.
    private func startsOnHls(_ station: Station) -> Bool {
        station.kind == .radio
            && station.liveStreams(skippingHls: maintenance != nil).first?.isHls == true
    }

    /// How far behind live HLS audio is assumed to be until its playhead
    /// is known: where its playlist starts playback before the playlist's
    /// end — 18 s live, `seekMode`'s offset in the start variants, whose
    /// `EXT-X-START` is -120 and -300 — plus the up to 15 s that end trails
    /// real time. Measured on the tvOS 27 simulator (2026-10-31): 19–27 s
    /// live, 116–133 s and 302–303 s in the 2 and 5 minute modes. Taking
    /// the far end means a live song is never shown before the listener can
    /// have reached it.
    private var assumedHlsLag: TimeInterval {
        max(seekMode.offset, Self.liveStartBeforeEnd) + Self.playlistEndDelay
    }

    /// Where HLS audio is assumed to be until its playhead is known:
    /// `assumedHlsLag` behind live, or up to `assumedHlsLagSpread` later.
    private var assumedAudioClock: SongClock {
        .audio(
            heardAt: Date().addingTimeInterval(-assumedHlsLag),
            uncertainty: Self.assumedHlsLagSpread
        )
    }

    /// Where the listener of the current station is on the broadcast
    /// timeline: where its song clock puts the audio, live when it follows
    /// the live timeline. "Melodii recente" counts back from that moment,
    /// so its times agree with the song shown, connecting and paused
    /// included. Before the playhead is known, from the middle of where
    /// the audio can be: counted from the far end, the times often turned
    /// a minute when the measured lag replaced it, just as the rows faded
    /// in.
    ///
    /// Paused at a known moment, the clock stops there, and stays stopped
    /// while a resume or a retry connects, until audio is heard again: as
    /// a lag behind live it grew with every second, and the times,
    /// recounted every 10 s from a lag read at the last redraw, climbed a
    /// minute and fell back with each poll.
    var heardClock: HeardClock {
        guard let station = currentStation,
              case .audio(let heardAt, let uncertainty) = songClock(for: station)
        else { return .behindLive(0) }
        if uncertainty == 0,
           isPlaybackPaused || audioStoppedAtProvider?() != nil {
            return .stopped(at: heardAt)
        }
        return .behindLive(Date().timeIntervalSince(heardAt) - uncertainty / 2)
    }

    /// Cheap diff that catches the fields the UI actually shows. Avoids
    /// re-publishing `stations` (and re-rendering every card) when
    /// only ignored fields like `uptime.timestamp` changed.
    private func hasMeaningfulChanges(old: [Station], new: [Station]) -> Bool {
        guard old.count == new.count else { return true }
        for (o, n) in zip(old, new) {
            if o.id != n.id ||
                o.songTitle != n.songTitle ||
                o.songArtist != n.songArtist ||
                // The like buttons name the song by its id, which an
                // aligned payload can bring for a song shown from the
                // history.
                o.nowPlaying?.song?.id != n.nowPlaying?.song?.id ||
                // The lyrics button: a payload can bring the lyrics of a
                // song shown from the history, or ones added meanwhile.
                o.songHasLyrics != n.songHasLyrics ||
                // The song's YouTube video, which its row in "Melodii
                // recente" opens: the API can add it while the song plays.
                o.songYoutubeUrl != n.songYoutubeUrl ||
                o.totalListeners != n.totalListeners ||
                o.isUp != n.isUp ||
                // Private stations refresh wholesale from the private
                // payload — playlist edits must reach the UI too.
                o.playlistItems != n.playlistItems {
                return true
            }
        }
        return false
    }

    // MARK: - Selection / playback

    /// Pick a station to play. The audio player observes `currentStation`
    /// and switches sources accordingly. Triggers a full refresh so the
    /// playing station's now-playing is fresh before audio starts.
    ///
    /// - Parameter browsingOrder: ids of the home screen as shown
    ///   (`homeOrder`); previous / next walk it. Nil when stepping
    ///   (Now Playing, remote commands) keeps the current one.
    func selectStation(_ picked: Station, browsingOrder: [Int]? = nil) {
        // The list's own copy: the screens hand over the one they show,
        // which under maintenance has none of its live data.
        let station = stations.first { $0.id == picked.id } ?? picked
        let previous = currentStation
        if let browsingOrder {
            self.browsingOrder = browsingOrder
        }
        // The station starts with the song its card shows, the live one,
        // on screen and in the system's Now Playing, though its audio,
        // heard minutes behind live, may still be in the song before. It
        // started with that earlier song: at the press the card and the
        // top of the home screen turned to it and to its picture, often
        // the station's logo, and back when the audio got there, which
        // read as the picture getting lost. From the card's song on, the
        // station's song follows its audio (`tunedInPlay`). The station
        // already playing keeps its value, which every merge keeps fresh.
        // The screen changes to the new station as a cut (`StationChange`).
        StationChange.cut {
            tuneIn(to: station, after: previous)
        }

        // Once the frame that shows the station is drawn: started here,
        // the fetches' first steps ran before it and drew the screen
        // again, and the analytics events took their time too.
        RunLoopFrame.afterCommit { [weak self] in
            self?.fetchAfterTuningIn(to: station)
            self?.reportListening(previous, station)
        }
    }

    /// The state that makes `station` the current one, after `previous`.
    private func tuneIn(to station: Station, after previous: Station?) {
        if station.id != previous?.id {
            // The audio fetches' cursor is the station before's moment: a
            // diff from it leaves out this station, whose song has not
            // changed since. The refresh at the tune-in reset it, and
            // when that failed the first fetch here missed the song.
            lastOffsetFetchTimestamp = 0
            tunedInPlay = presented(station).songStartDate.map { (station.id, $0) }
            let tunedIn = merged(
                station, live: nil, offset: nil,
                clock: tuneInClock(for: station)
            )
            currentStation = presented(tunedIn)
            // The list holds the station as Now Playing shows it, as every
            // merge leaves it: a merge whose song the card's copy already
            // had changed nothing, and Now Playing kept no song, then the
            // station's name, when the refresh at the tune-in failed.
            if let index = stations.firstIndex(where: { $0.id == station.id }),
               stations[index].nowPlaying != tunedIn.nowPlaying {
                stations[index] = tunedIn
            }
        }
        recordShownSong()
        recordRecent(slug: station.slug)
        playCountTracker.stationPicked(station.slug)
    }

    /// What a tune-in to `station` fetches.
    private func fetchAfterTuningIn(to station: Station) {
        // Eagerly seed song history for this station so the
        // "Melodii recente" list in NowPlayingView is already
        // populated by the time the user lands on it. No-op while
        // the API's history of the station is current (an open in
        // the last 10 minutes). Then those of the stations before
        // and after it, the likeliest next tune-ins: with theirs in,
        // previous / next list their recent songs at once.
        Task { [weak self] in
            await self?.loadSongHistoryIfNeeded(for: station.slug)
            await self?.loadNeighbourHistories(of: station)
        }

        // Tell the sync engine the user just picked a station.
        Task { [weak self] in
            await self?.enqueueSync(.stationPlayed)
        }
    }

    /// Previous / next walk `order` from now on: the row Now Playing was
    /// opened from for the station that already plays. `selectStation`
    /// sets it for a station it tunes in to.
    func browse(_ order: [Int]) {
        browsingOrder = order
    }

    /// PostHog: stops the previous listening session (if any) and starts
    /// a new one, so dashboards can compute listen-duration distributions.
    static func reportToAnalytics(from previous: Station?, to station: Station) {
        if let previous, previous.id != station.id {
            Analytics.listeningStopped(
                stationSlug: previous.slug,
                stationTitle: previous.title,
                stationId: previous.id,
                durationSeconds: 0,            // tvOS doesn't track yet
                reason: "station_switch"
            )
        }
        Analytics.listeningStarted(
            stationSlug: station.slug,
            stationTitle: station.title,
            stationId: station.id,
            stationType: station.kindAnalyticsValue
        )
    }

    /// Called by `RootView` when the scene becomes `.active` after being
    /// in the background. Coming back is a natural boundary, so the lists
    /// are ranked again first, with the data at hand — reordering a second
    /// later, when the refresh lands, would move cards under the listener
    /// — then a full refresh picks up what changed while the app was away.
    func onAppResumed() async {
        refreshListOrders()
        await enqueueSync(.appResumed)
    }

    /// Fetches `/stations-metadata-history` for the given slug and seeds
    /// `songHistory`. Skipped while the station's history is current
    /// (`SongHistoryStore.hasCurrentHistory`), so re-entry to it is
    /// instant. A fetch the API did not answer is tried again with each
    /// sync while the station plays; one it answered without a history,
    /// at the next tune-in.
    func loadSongHistoryIfNeeded(for slug: String) async {
        guard !slug.isEmpty,
              !songHistory.hasCurrentHistory(for: slug)
        else { return }
        // Under maintenance no history shows, and the API would only say
        // so again: it is fetched once the maintenance ends, as one the
        // API left unanswered.
        guard maintenance == nil else {
            failedSongHistory.insert(slug)
            unansweredSongHistory.insert(slug)
            return
        }
        guard songHistoryRequests.insert(slug).inserted else { return }
        defer { songHistoryRequests.remove(slug) }
        let history: [SongHistoryItem]
        do {
            history = try await repository.fetchSongHistory(stationSlug: slug)
        } catch {
            apiFailed(error, context: nil)
            failedSongHistory.insert(slug)
            if Self.isAnsweredWithoutHistory(error) {
                unansweredSongHistory.remove(slug)
            } else {
                unansweredSongHistory.insert(slug)
            }
            return
        }
        failedSongHistory.remove(slug)
        unansweredSongHistory.remove(slug)
        songHistory.seed(Self.songEntries(history), for: slug)
        // The plays can tell the song an HLS listener hears before the
        // audio-aligned payload does (`StationMetadataMerge.audibleSong`).
        if slug == currentStation?.slug {
            applyMerge(live: nil, offset: nil)
        }
    }

    /// Adds the older songs of `slug` under "Melodii recente" as the
    /// listener nears its end: the hour before the oldest one fetched
    /// (`SongHistoryPaging`), and the ones before it while they bring no
    /// song, until the paging stops. One request at a time per station; a
    /// call meanwhile does nothing. A history older than its lifetime is
    /// fetched again first, so the list runs on from the songs since.
    func loadOlderSongHistory(for slug: String) async {
        guard !slug.isEmpty else { return }
        await loadSongHistoryIfNeeded(for: slug)
        while let range = songHistory.beginOlderPage(for: slug) {
            let history: [SongHistoryItem]
            do {
                history = try await repository.fetchSongHistory(
                    stationSlug: slug, from: range.start, to: range.end
                )
            } catch {
                songHistory.olderPageFailed(for: slug)
                return
            }
            let newPlays = songHistory.appendOlder(
                Self.songEntries(history), covering: range, for: slug
            )
            if newPlays > 0 { return }
        }
    }

    /// The history's songs as plays; an entry without a song is none.
    private static func songEntries(_ history: [SongHistoryItem]) -> [SongEntry] {
        history.compactMap { item in
            guard let song = item.song else { return nil }
            return SongEntry(
                title: song.name,
                artist: song.artist?.name ?? "",
                songId: song.id,
                timestamp: item.date,
                thumbnailUrl: song.thumbnailUrl ?? song.artist?.thumbnailUrl,
                hasLyrics: song.hasLyrics,
                categories: song.categories,
                youtubeUrl: song.youtubeUrl
            )
        }
    }

    /// Loads the song histories of the stations after and before
    /// `station` (see `nextStation`). Radio only: TV and
    /// playlist stations show no songs.
    ///
    /// Each once: in a row of two both are the other station. Not one
    /// whose history just failed, which a tune-in asks for again.
    private func loadNeighbourHistories(of station: Station) async {
        let neighbours = [
            nextStation(after: station),
            previousStation(before: station),
        ]
        var slugs: [String] = []
        for neighbour in neighbours.compactMap({ $0 })
        where neighbour.kind == .radio && neighbour.id != station.id
            && !failedSongHistory.contains(neighbour.slug)
            && !slugs.contains(neighbour.slug) {
            slugs.append(neighbour.slug)
        }
        for slug in slugs {
            await loadSongHistoryIfNeeded(for: slug)
        }
    }

    /// Whether a failed history fetch was the API's answer: no history for
    /// the station (one the endpoint does not know, a private one, comes
    /// back as an error that does not decode as a history) or a refusal.
    /// No connection, a timeout or a server fault went unanswered.
    private static func isAnsweredWithoutHistory(_ error: Error) -> Bool {
        switch error {
        case APIError.decoding:
            return true
        case APIError.http(let status):
            return (400..<500).contains(status)
        default:
            return false
        }
    }

    /// Every station in the phone's "Pentru tine" order (see
    /// `StationSortService.recommended`), private stations first.
    var forYouStations: [Station] {
        StationSortService.sort(
            shownStations,
            by: .recommended,
            playCounts: playCounts,
            favoriteSlugs: favorites.members,
            privateIds: privateStationIds
        )
    }

    /// Stations sorted using the user's saved preference. Private
    /// stations pin to the very top in every sort mode; favorites bubble
    /// to the top of the recommended list (matches the Flutter behavior).
    var sortedStations: [Station] {
        StationSortService.sort(
            shownStations,
            by: sortOption,
            playCounts: playCounts,
            favoriteSlugs: favorites.members,
            privateIds: privateStationIds
        )
    }

    /// The station after `station` on the home screen, wrapping around
    /// at the end. Used by "Postul următor" in Now Playing and by the
    /// remote's next-track command.
    func nextStation(after station: Station) -> Station? {
        adjacentStation(to: station, step: 1)
    }

    /// The station before `station` on the home screen, wrapping around
    /// at the beginning.
    func previousStation(before station: Station) -> Station? {
        adjacentStation(to: station, step: -1)
    }

    /// Walks the browsing snapshot; a station outside it (e.g. reached
    /// some other way), or alone in it, walks the home screen as it is
    /// now. Ids of stations that left the catalog, or that the listener
    /// hid, are skipped; `station` itself keeps its place, so stepping
    /// from a station hidden while it plays goes on from where it stood.
    private func adjacentStation(to station: Station, step: Int) -> Station? {
        let byId = Dictionary(
            shownStations.map { ($0.id, $0) },
            uniquingKeysWith: { first, _ in first }
        )
        guard let id = StationOrder.neighbor(
            of: station.id,
            step: step,
            in: browsingOrder.filter { byId[$0] != nil || $0 == station.id },
            orElseIn: homeOrder
        ) else { return nil }
        return byId[id]
    }

    /// Every station on the home screen, in the order its rows show them:
    /// "Favorite" first, then each row, a station at its first place.
    /// Previous / next walk it (the user: "go through all the stations
    /// like they are on the homepage, starting with favorite and so on");
    /// they walked the row the station was opened from, three stations
    /// for three favorites.
    var homeOrder: [Int] {
        var seen = Set<Int>()
        return homeShelves.flatMap(\.stations).map(\.id).filter { seen.insert($0).inserted }
    }

    // MARK: - On-screen order

    /// A list as its row shows it: in its fixed order, with every
    /// station's current values (song, listeners, uptime).
    func displayedStations(in list: StationList) -> [Station] {
        guard let order = listOrders[list] else {
            return ranked(list).map(presented)
        }
        return order.arrange(members(of: list)).map(presented)
    }

    /// The home screen's rows, each in its fixed order (see
    /// `HomeShelves.build`): the stations `stationFilter` shows, in the
    /// categories and the layout of `homeDisplay`. The one place the rows
    /// come from: the page, previous / next and the hero all follow it.
    var homeShelves: [StationShelf] {
        homeDisplay.arrange(categoryShelves)
    }

    /// Every row the stations shown fill, before `homeDisplay` picks
    /// among them: what Settings' category list offers.
    var categoryShelves: [StationShelf] {
        HomeShelves.build(
            all: displayedStations(in: .all),
            favorites: displayedStations(in: .favorites),
            forYou: displayedStations(in: .forYou),
            groups: stationGroups
        )
    }

    /// The station the top of the home screen shows over `shelves` (see
    /// `HomeHeroStation`).
    func homeHero(in shelves: [StationShelf]) -> HomeHeroStation? {
        HomeHeroStation.pick(
            current: currentStation,
            heardLast: lastPlayedStation.map(presented),
            shelves: shelves
        )
    }

    /// The station played last (`recentSlugs`), while the catalog still
    /// lists it.
    var lastPlayedStation: Station? {
        guard let slug = recentSlugs.first else { return nil }
        return shownStations.first { $0.slug == slug }
    }

    /// The station of `slug`, which a link opened (`StationDeepLink`, the
    /// Top Shelf's), with the home screen row it then plays in, as if its
    /// card there were pressed: "Favorite" for a favorite, the Top Shelf
    /// listing those first; else the first category row that lists it,
    /// not "Pentru tine", which lists every station.
    /// Nil when the catalog does not list the station.
    func linkedStation(slug: String) -> (station: Station, shelf: StationShelf?)? {
        guard let station = stations.first(where: { $0.slug == slug }) else {
            return nil
        }
        let shelf = homeShelves.first { shelf in
            shelf.id != .forYou
                && shelf.stations.contains { $0.id == station.id }
        }
        return (station, shelf)
    }

    /// Ranks one list again. Called at natural boundaries only:
    /// changing the sort, and the listener moving a favorite.
    func refreshOrder(of list: StationList) {
        guard hasLoadedCatalog else { return }
        let order = StationOrder(ranked(list))
        guard listOrders[list] != order else { return }
        listOrders[list] = order
    }

    /// Ranks every list again: the first catalog load and the app
    /// returning to the foreground.
    func refreshListOrders() {
        guard hasLoadedCatalog else { return }
        var orders: [StationList: StationOrder] = [:]
        for list in StationList.allCases {
            orders[list] = StationOrder(ranked(list))
        }
        guard orders != listOrders else { return }
        listOrders = orders
    }

    /// The list in its live ranking.
    private func ranked(_ list: StationList) -> [Station] {
        switch list {
        case .all: return sortedStations
        case .favorites: return favoriteStations
        case .forYou: return forYouStations
        }
    }

    /// The list's stations without ranking them — newcomers are appended
    /// in this order. Only the list of every station has a costly
    /// ranking to skip.
    private func members(of list: StationList) -> [Station] {
        switch list {
        case .all, .forYou: return shownStations
        case .favorites: return ranked(list)
        }
    }

    /// Counts a play once the station picked has played for 30 s, as on
    /// the phone (see `PlayCountTracker`).
    private lazy var playCountTracker = PlayCountTracker { [weak self] slug in
        self?.incrementPlayCount(slug: slug)
    }

    /// Whether the current station's audio plays (not connecting, not
    /// paused, not failed). Set by `PlaybackCoordinator`.
    func audioPlayingChanged(_ playing: Bool) {
        playCountTracker.playingChanged(playing)
    }

    private func incrementPlayCount(slug: String) {
        playCounts[slug, default: 0] += 1
        defaults.set(playCounts, forKey: Keys.playCounts)
    }

    // MARK: - Favorites

    func isFavorite(_ station: Station) -> Bool {
        favorites.contains(station.slug)
    }

    /// Adds the station to the favorites, last, or removes it.
    func toggleFavorite(_ station: Station) {
        let willBeFavorite = favorites.toggle(station.slug)
        defaults.set(favorites.slugs, forKey: Keys.favorites)
        Analytics.favoriteToggled(
            stationSlug: station.slug,
            willBeFavorite: willBeFavorite
        )
    }

    /// In the listener's order (see `FavoriteList`). A hidden station
    /// leaves "Favorite" too, yet stays a favorite in `favorites`: shown
    /// again, it comes back to the row in its place.
    var favoriteStations: [Station] {
        favorites.stations(among: shownStations)
    }

    /// Moves a favorite `step` places along "Favorite" as the row shows
    /// it, stopping at the row's ends (see `FavoriteMove`). Returns
    /// whether it moved.
    @discardableResult
    func moveFavorite(_ station: Station, by step: Int) -> Bool {
        let shown = displayedStations(in: .favorites).map(\.slug)
        guard let moved = favorites.moving(
            station.slug, by: step, amongShown: shown
        ) else { return false }
        arrangeFavorites(moved)
        return true
    }

    /// Moves a favorite to the start of "Favorite".
    @discardableResult
    func moveFavoriteFirst(_ station: Station) -> Bool {
        moveFavorite(station, by: -favorites.slugs.count)
    }

    /// Puts the favorites back in the order of `slugs`: a move given up.
    func restoreFavoriteOrder(_ slugs: [String]) {
        arrangeFavorites(favorites.arranged(asShown: slugs))
    }

    /// Takes `arranged`, the same favorites in another order, and shows
    /// the row in it at once: the row otherwise keeps the order it was
    /// last ranked in (`listOrders`).
    private func arrangeFavorites(_ arranged: FavoriteList) {
        guard arranged != favorites else { return }
        favorites = arranged
        defaults.set(favorites.slugs, forKey: Keys.favorites)
        refreshOrder(of: .favorites)
    }

    /// Saves from before the favorites kept their order hold them in no
    /// particular order, while "Favorite" showed them in catalog order.
    /// The first catalog shown arranges them that way, once, so they do
    /// not come back reshuffled.
    private func keepShownFavoriteOrder() {
        guard !defaults.bool(forKey: Keys.favoriteOrderKept) else { return }
        favorites = favorites.arranged(asShown: stations.map(\.slug))
        defaults.set(favorites.slugs, forKey: Keys.favorites)
        defaults.set(true, forKey: Keys.favoriteOrderKept)
    }

    // MARK: - Recents

    /// The stations played lately, the last one first. The home screen
    /// shows that one at its top after a launch (`lastPlayedStation`);
    /// the row that listed them all is gone (see `HomeShelves.build`).
    private func recordRecent(slug: String) {
        recentSlugs.removeAll { $0 == slug }
        recentSlugs.insert(slug, at: 0)
        if recentSlugs.count > 20 {
            recentSlugs.removeLast(recentSlugs.count - 20)
        }
        defaults.set(recentSlugs, forKey: Keys.recents)
    }

    private enum Keys {
        /// The favorite slugs, in the listener's order since
        /// `favoriteOrderKept` is set.
        static let favorites = "tv.favoriteSlugs"
        static let favoriteOrderKept = "tv.favoriteOrderKept"
        static let recents = "tv.recentSlugs"
        static let sort = "tv.sortOption"
        static let playCounts = "tv.playCounts"
        static let privateStations = "tv.privateStations"
        static let seekMode = "tv.seekMode"
    }
}

// MARK: - Metadata merge policy

/// Which payload may set the song a station shows.
///
/// `/stations-metadata` answers for one moment: the live timeline (wall
/// clock) or the moment the HLS audio is at (its PROGRAM-DATE-TIME,
/// ~18–30 s behind live). For that half minute after every song change
/// the two disagree; letting both set the playing station's song made
/// Now Playing flip between them and the history read A, B, A.
enum SongClock: Equatable {
    /// The song follows the live timeline: every station that is not
    /// playing, and a playing direct (MP3/AAC) stream, which is live. A
    /// radio station heard over HLS that is not playing then shows the
    /// song a tune-in to it is heard in (`AppState.listeningSongs`).
    case live
    /// The playing HLS station: its song follows the audio, which is at
    /// `heardAt` on the broadcast timeline — the playhead's
    /// PROGRAM-DATE-TIME; paused, where it was paused; while the station
    /// connects again, as far behind live as it was last heard. Before
    /// that it is an estimate: the earliest the audio can be, which it may
    /// be up to `uncertainty` past. Also a paused direct stream, whose
    /// audio stopped where it was paused.
    case audio(heardAt: Date, uncertainty: TimeInterval = 0)

    /// Where the audio is on the audio clock (at the earliest, for an
    /// estimate); nil on the live one.
    var heardAt: Date? {
        guard case .audio(let heardAt, _) = self else { return nil }
        return heardAt
    }
}

/// Where the listener is on the broadcast timeline, which "Melodii
/// recente" counts its times back from (`AppState.heardClock`).
enum HeardClock: Equatable {
    /// Moving with the wall clock, this many seconds behind it.
    case behindLive(TimeInterval)
    /// Stopped at a moment: the station is paused there.
    case stopped(at: Date)

    /// The broadcast moment the listener is at when the wall clock reads
    /// `date`.
    func heardNow(at date: Date) -> Date {
        switch self {
        case .behindLive(let lag): return date.addingTimeInterval(-lag)
        case .stopped(let moment): return moment
        }
    }
}

/// Pure merge of one station with its metadata payloads.
enum StationMetadataMerge {
    /// - Parameters:
    ///   - station: the station to update. After a full refresh its song
    ///     is the catalog's, i.e. the live one.
    ///   - shown: the song on screen; only the `.audio` clock uses it.
    ///   - live: the station's entry in a live payload, if any.
    ///   - offset: its entry in an audio-aligned payload, if any. Ignored
    ///     on the `.live` clock: it describes the playing station's audio
    ///     moment, which lags every other station's live song.
    ///   - history: the play the song history knows the audio to be in
    ///     (`SongHistoryStore.play(heardAt:uncertainty:for:)`); only the
    ///     `.audio` clock uses it.
    ///   - latestLive: the station's newest live song, kept from the live
    ///     payloads that no longer name it; only the `.audio` clock uses it.
    ///   - tunedInAt: the start of the play the listener tuned in to (see
    ///     `audibleSong`); only the `.audio` clock uses it.
    static func merged(
        _ station: Station,
        shown: NowPlaying? = nil,
        live: StationMetadata?,
        offset: StationMetadata?,
        history: NowPlaying? = nil,
        latestLive: NowPlaying? = nil,
        tunedInAt: Date? = nil,
        clock: SongClock
    ) -> Station {
        switch clock {
        case .live:
            guard let live else { return station }
            return station.merging(live, liveListeners: live.listeners)
        case .audio(let heardAt, _):
            var copy = station
            copy.nowPlaying = audibleSong(
                shown: shown,
                catalog: station.nowPlaying,
                live: live?.now_playing,
                offset: offset?.now_playing,
                history: history,
                latestLive: latestLive,
                tunedInAt: tunedInAt,
                heardAt: heardAt
            )
            // Listeners and uptime describe now, not the audio's moment.
            copy.totalListeners = live?.listeners ?? station.totalListeners
            copy.uptime = live?.uptime ?? offset?.uptime ?? station.uptime
            return copy
        }
    }

    /// The song an HLS listener hears when the audio is at `heardAt`: the
    /// newest song known to have started by then.
    ///
    /// Every source can know it. The audio-aligned payload was asked for
    /// the audio's own moment, so its song is heard by definition; the
    /// live payload, the catalog, the screen, the song history and the
    /// newest live song kept from earlier payloads count once the audio has
    /// reached their song's start. The kept one moves the title on when
    /// the fetch at the moment the audio reached the song brought nothing:
    /// a live diff names a station only for a minute or two after its
    /// change, before a listener two or five minutes behind gets there,
    /// and without it the title waited up to 5 minutes for the safety-net
    /// fetch. A song the audio has
    /// not reached is not taken, whoever brought it: the title would run
    /// ahead of the audio and flip back. Ignoring live payloads altogether
    /// instead left the title a song behind whenever no aligned fetch
    /// followed a change. The newest reached song wins, so an aligned
    /// payload rounded down to its 10 s timestamp, from just before a
    /// change, cannot take back a song the audio has reached; a tie goes to
    /// the fresher source.
    ///
    /// The play the listener tuned in to is the exception: the song the
    /// station's card showed at the press, which started at `tunedInAt`,
    /// counts as reached from the press on, though the audio, minutes
    /// behind live, is still in the song before. The listener picked the
    /// station by that song and its picture: with the song heard shown
    /// instead, the card and the top of the home screen turned to the
    /// earlier song at the press, with the station's logo when that song
    /// has no picture, and back when the audio got there. The songs after
    /// it wait for the audio as above.
    ///
    /// When no song is known to be reached — the card showed none at the
    /// tune-in, and one has started since — none is shown rather than the
    /// live one minutes ahead of the audio; only a song whose start is
    /// unknown stays, as the best guess.
    static func audibleSong(
        shown: NowPlaying?,
        catalog: NowPlaying?,
        live: NowPlayingMetadata?,
        offset: NowPlayingMetadata?,
        history: NowPlaying? = nil,
        latestLive: NowPlaying? = nil,
        tunedInAt: Date? = nil,
        heardAt: Date
    ) -> NowPlaying? {
        let reachedBy = tunedInAt.map { max($0, heardAt) } ?? heardAt
        let candidates: [AudibleCandidate] = [
            offset.map { AudibleCandidate($0, isAudioAligned: true) },
            live.map { AudibleCandidate($0, isAudioAligned: false) },
            catalog.map(AudibleCandidate.init),
            shown.map(AudibleCandidate.init),
            history.map(AudibleCandidate.init),
            latestLive.map(AudibleCandidate.init),
        ].compactMap { $0 }
        var best: (candidate: AudibleCandidate, start: Date)?
        for candidate in candidates {
            let start = candidate.start
            let isReached = candidate.isAudioAligned
                || start.map { $0 <= reachedBy } == true
            guard isReached else { continue }
            let rank = start ?? .distantPast
            if let best, best.start >= rank { continue }
            best = (candidate, rank)
        }
        guard let winner = best?.candidate else {
            return [shown, catalog].lazy.compactMap { $0 }.first {
                AudibleCandidate($0).start == nil
            }
        }
        // The play's recording start, then its rate, are measured after it
        // starts: a source fetched before lacks them while another of the
        // same play has them. Start and rate come from the same source.
        let samePlay = candidates.filter {
            $0.timestamp == winner.timestamp && $0.song?.id == winner.song?.id
        }
        let measured = samePlay.first { $0.recordingRate != nil }
            ?? samePlay.first { $0.recordingStartedAt != nil }
        return NowPlaying(
            id: (shown ?? catalog)?.id ?? 0,
            timestamp: winner.timestamp,
            song: winner.song,
            recordingStartedAt: measured?.recordingStartedAt,
            recordingRate: measured?.recordingRate
        )
    }
}

private extension NowPlaying {
    /// A play of the song history as a station's song, with the song's id
    /// when the history has it: a like of it names the song. Without one,
    /// the review would rate the station instead.
    init(play: SongEntry) {
        self.init(
            id: 0,
            timestamp: SongTimestamp.string(from: play.timestamp),
            song: Song(
                id: play.songId,
                name: play.title,
                thumbnailUrl: play.thumbnailUrl,
                artist: play.artist.isEmpty
                    ? nil
                    : Artist(id: 0, name: play.artist, thumbnailUrl: nil),
                hasLyrics: play.hasLyrics,
                categories: play.categories,
                youtubeUrl: play.youtubeUrl
            )
        )
    }
}

/// One source's idea of the playing station's song.
private struct AudibleCandidate {
    let timestamp: String?
    let song: Song?
    let recordingStartedAt: String?
    let recordingRate: Double?
    /// Asked for at the audio's own moment, so heard by definition.
    let isAudioAligned: Bool

    init(_ payload: NowPlayingMetadata, isAudioAligned: Bool) {
        timestamp = payload.timestamp
        song = payload.song
        recordingStartedAt = payload.recording_started_at
        recordingRate = payload.recording_rate
        self.isAudioAligned = isAudioAligned
    }

    init(_ nowPlaying: NowPlaying) {
        timestamp = nowPlaying.timestamp
        song = nowPlaying.song
        recordingStartedAt = nowPlaying.recordingStartedAt
        recordingRate = nowPlaying.recordingRate
        isAudioAligned = false
    }

    /// When the song started on the broadcast timeline.
    var start: Date? { timestamp.flatMap(SongTimestamp.date(from:)) }
}
