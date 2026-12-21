package com.eddyizm.tempus.helper

import android.content.Context
import com.eddyizm.tempus.App

/**
 * Drift: notifies new releases from the artists you listen to (Undertow's "missing releases").
 * The first check stores them silently, then one notification per unseen record (max 5 per run).
 */
object DriftReleases {
    private const val KEY = "drift_known_releases"
    private const val CHANNEL = "drift_releases"

    @JvmStatic
    fun check(context: Context) {
        val res = DriftMixes.fetch() ?: return
        val all = res.mixes.flatMap { it.missing }.distinctBy { it.deezerId }
        val prefs = App.getInstance().preferences
        val known = prefs.getString(KEY, null)
        val ids = all.map { it.deezerId.toString() }
        if (known != null) {
            val seen = known.split(',').toSet()
            all.filter { it.deezerId.toString() !in seen }.take(5).forEach { notify(context, it) }
        }
        prefs.edit().putString(KEY, ((known?.split(',').orEmpty()) + ids).distinct().takeLast(500).joinToString(",")).apply()
    }

    @android.annotation.SuppressLint("MissingPermission") // areNotificationsEnabled() covers it
    private fun notify(ctx: Context, r: DriftMixes.MissingRelease) {
        val nm = androidx.core.app.NotificationManagerCompat.from(ctx)
        if (!nm.areNotificationsEnabled()) return
        if (android.os.Build.VERSION.SDK_INT >= 26) {
            (ctx.getSystemService(Context.NOTIFICATION_SERVICE) as android.app.NotificationManager).createNotificationChannel(
                android.app.NotificationChannel(CHANNEL, ctx.getString(com.eddyizm.tempus.R.string.drift_group_releases), android.app.NotificationManager.IMPORTANCE_DEFAULT))
        }
        val pi = android.app.PendingIntent.getActivity(ctx, r.deezerId.toInt(), openIntent(ctx, r),
            android.app.PendingIntent.FLAG_IMMUTABLE or android.app.PendingIntent.FLAG_UPDATE_CURRENT)
        val n = androidx.core.app.NotificationCompat.Builder(ctx, CHANNEL)
            .setSmallIcon(com.eddyizm.tempus.R.drawable.ic_launcher_monochrome)
            .setContentTitle(ctx.getString(com.eddyizm.tempus.R.string.drift_releases_new_title, r.artist)).setContentText(r.title).setContentIntent(pi).setAutoCancel(true).build()
        runCatching { nm.notify(("rel" + r.deezerId).hashCode(), n) }
    }

    private const val EXTRA_OPEN = "drift_open_release"

    // Explicit and single top: a running app gets it in onNewIntent, where the launcher intent would only bring it forward.
    private fun openIntent(ctx: Context, r: DriftMixes.MissingRelease) =
        android.content.Intent(ctx, com.eddyizm.tempus.ui.activity.MainActivity::class.java)
            .setAction("$EXTRA_OPEN.${r.deezerId}")
            .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK or android.content.Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .putExtras(com.eddyizm.tempus.ui.fragment.DriftRemoteAlbumFragment.args(r.deezerId, r.title, r.artist, r.cover))
            .putExtra(EXTRA_OPEN, true)

    /** Opens the record a release notification points at, once. Returns false when the intent is not one. */
    @JvmStatic
    fun openFrom(activity: com.eddyizm.tempus.ui.activity.MainActivity, intent: android.content.Intent?): Boolean {
        if (intent?.getBooleanExtra(EXTRA_OPEN, false) != true) return false
        val nav = activity.navController ?: return false
        intent.removeExtra(EXTRA_OPEN)
        val args = android.os.Bundle(intent.extras ?: return false)
        // The record would open behind a full-screen player
        activity.findViewById<android.view.View>(com.eddyizm.tempus.R.id.player_bottom_sheet)?.let {
            val sheet = com.google.android.material.bottomsheet.BottomSheetBehavior.from(it)
            if (sheet.state == com.google.android.material.bottomsheet.BottomSheetBehavior.STATE_EXPANDED)
                sheet.state = com.google.android.material.bottomsheet.BottomSheetBehavior.STATE_COLLAPSED
        }
        return runCatching { nav.navigate(com.eddyizm.tempus.R.id.driftRemoteAlbumFragment, args) }.isSuccess
    }
}
