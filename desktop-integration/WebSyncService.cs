using System.IO.Compression;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using Clutch.Core.Constants;
using Clutch.Data;
using Clutch.Data.Coach;
using Microsoft.EntityFrameworkCore;

namespace Clutch.Services.Sync;

/// <summary>
/// Опциональный сервис прямой синхронизации из десктопного ClutchCS2 (.NET 10) в ClutchCS2 Web API.
/// НЕ требует изменения моделей или миграций EF Core.
/// Вызывается, например, в конце DataSyncCoordinator.SyncAllAsync или по кнопке в SettingsView.
/// </summary>
public sealed class WebSyncService
{
    private readonly IDbContextFactory<ClutchDbContext> _dbFactory;
    private readonly IDbContextFactory<CoachDbContext> _coachDbFactory;
    private readonly HttpClient _httpClient;

    public WebSyncService(
        IDbContextFactory<ClutchDbContext> dbFactory,
        IDbContextFactory<CoachDbContext> coachDbFactory,
        HttpClient httpClient)
    {
        _dbFactory = dbFactory;
        _coachDbFactory = coachDbFactory;
        _httpClient = httpClient;
    }

    public async Task<string> PushRealStatsAsync(string webApiBaseUrl, string syncKey, CancellationToken ct = default)
    {
        await using var db = await _dbFactory.CreateDbContextAsync(ct);
        await using var coachDb = await _coachDbFactory.CreateDbContextAsync(ct);

        var profiles = await db.PlayerProfiles
            .AsNoTracking()
            .Where(p => !p.IsDemoData)
            .ToListAsync(ct);

        var matches = await db.Matches
            .AsNoTracking()
            .Where(m => !m.IsDemoData && m.Source != Models.Enums.DataSourceType.DemoMode)
            .Include(m => m.PlayerStats)
            .Include(m => m.Rounds)
            .OrderBy(m => m.PlayedAtUtc)
            .ToListAsync(ct);

        var matchIds = matches.Select(m => m.Id).ToHashSet();

        var cRounds = (await coachDb.Rounds.AsNoTracking().ToListAsync(ct)).Where(x => matchIds.Contains(x.MatchRecordId)).GroupBy(x => x.MatchRecordId).ToDictionary(g => g.Key, g => g.ToList());
        var cKills = (await coachDb.Kills.AsNoTracking().ToListAsync(ct)).Where(x => matchIds.Contains(x.MatchRecordId)).GroupBy(x => x.MatchRecordId).ToDictionary(g => g.Key, g => g.ToList());
        var cGrenades = (await coachDb.Grenades.AsNoTracking().ToListAsync(ct)).Where(x => matchIds.Contains(x.MatchRecordId)).GroupBy(x => x.MatchRecordId).ToDictionary(g => g.Key, g => g.ToList());
        var cTracks = (await coachDb.Tracks.AsNoTracking().ToListAsync(ct)).Where(x => matchIds.Contains(x.MatchRecordId)).GroupBy(x => x.MatchRecordId).ToDictionary(g => g.Key, g => g.ToList());
        var cFindings = (await coachDb.Findings.AsNoTracking().ToListAsync(ct)).Where(x => matchIds.Contains(x.MatchRecordId)).GroupBy(x => x.MatchRecordId).ToDictionary(g => g.Key, g => g.ToList());
        var cAnalyses = (await coachDb.Analyses.AsNoTracking().ToListAsync(ct)).Where(x => matchIds.Contains(x.MatchRecordId)).ToDictionary(x => x.MatchRecordId);

        var payload = new
        {
            schema_version = "1.0",
            desktop_version = AppInfo.Version,
            exported_at_utc = DateTime.UtcNow.ToString("O"),
            source_host = Environment.MachineName,
            profiles,
            matches = matches.Select(m => new
            {
                m.ExternalMatchId, m.TrackedSteamId64, PlayedAtUtc = m.PlayedAtUtc.ToString("O"),
                m.MapName, m.GameMode, Outcome = (int)m.Outcome, m.TeamScore, m.OpponentScore,
                m.TotalRounds, m.DurationSeconds, Source = (int)m.Source, m.DemoFilePath, m.IsDemoData,
                m.PlayerKills, m.PlayerDeaths, m.PlayerAssists, m.PlayerHeadshots, m.PlayerHeadshotPercentage,
                m.PlayerDamage, m.PlayerAdr, m.PlayerKast, m.PlayerRating, m.PlayerMvps,
                m.PlayerOpeningKills, m.PlayerOpeningDeaths,
                m.PlayerMultiKills2K, m.PlayerMultiKills3K, m.PlayerMultiKills4K, m.PlayerMultiKills5K,
                m.PlayerUtilityDamage, m.PlayerEnemiesFlashed, ImportedAtUtc = m.ImportedAtUtc.ToString("O"),
                PlayerStats = m.PlayerStats.Select(p => new
                {
                    p.SteamId64, p.PlayerName, StartingSide = (int)p.StartingSide,
                    p.IsTrackedPlayerTeam, p.IsTrackedPlayer, p.Kills, p.Deaths, p.Assists,
                    p.Headshots, p.HeadshotPercentage, p.TotalDamage, p.Adr, p.Kast, p.Rating,
                    p.Mvps, p.OpeningKills, p.OpeningDeaths
                }),
                Rounds = m.Rounds.Select(r => new
                {
                    r.RoundNumber, PlayerSide = (int)r.PlayerSide, WinnerSide = (int)r.WinnerSide,
                    r.DidTrackedTeamWin, r.EndReason, r.PlayerKillsInRound, r.PlayerDamageInRound,
                    r.PlayerSurvived, r.PlayerGotKast
                }),
                Coach = cRounds.ContainsKey(m.Id) || cAnalyses.ContainsKey(m.Id) ? new
                {
                    Rounds = cRounds.GetValueOrDefault(m.Id),
                    Kills = cKills.GetValueOrDefault(m.Id),
                    Grenades = cGrenades.GetValueOrDefault(m.Id),
                    Tracks = cTracks.GetValueOrDefault(m.Id)?.Select(t => new
                    {
                        t.RoundNumber, t.SteamId, Side = (int)t.Side,
                        SamplesBase64 = Convert.ToBase64String(t.Samples)
                    }),
                    Findings = cFindings.GetValueOrDefault(m.Id),
                    Analysis = cAnalyses.GetValueOrDefault(m.Id)
                } : null
            })
        };

        var jsonBytes = JsonSerializer.SerializeToUtf8Bytes(payload);
        using var ms = new MemoryStream();
        await using (var gz = new GZipStream(ms, CompressionLevel.Optimal, leaveOpen: true))
            await gz.WriteAsync(jsonBytes, ct);
        ms.Position = 0;

        using var req = new HttpRequestMessage(HttpMethod.Post, $"{webApiBaseUrl.TrimEnd('/')}/api/sync/upload");
        req.Headers.Add("X-Sync-Key", syncKey);
        req.Content = new ByteArrayContent(ms.ToArray());
        req.Content.Headers.ContentType = new System.Net.Http.Headers.MediaTypeHeaderValue("application/json");
        req.Content.Headers.ContentEncoding.Add("gzip");

        using var resp = await _httpClient.SendAsync(req, ct);
        var body = await resp.Content.ReadAsStringAsync(ct);
        resp.EnsureSuccessStatusCode();
        return body;
    }
}
