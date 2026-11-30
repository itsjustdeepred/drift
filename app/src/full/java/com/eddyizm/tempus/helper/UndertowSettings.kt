package com.eddyizm.tempus.helper

import android.content.Intent
import android.net.Uri
import android.text.InputType
import android.widget.Toast
import androidx.preference.EditTextPreference
import androidx.preference.Preference
import androidx.preference.PreferenceFragmentCompat
import com.eddyizm.tempus.R

/** Drift: Undertow is configured in Settings (address, token, connection test, web panel). */
object UndertowSettings {
    fun setup(f: PreferenceFragmentCompat) {
        f.findPreference<EditTextPreference>(Undertow.KEY_URL)?.let { p ->
            if (p.text.isNullOrEmpty()) p.text = Undertow.url
            p.setOnBindEditTextListener { it.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI }
        }
        f.findPreference<EditTextPreference>(Undertow.KEY_TOKEN)?.let { p ->
            p.setOnBindEditTextListener { it.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD }
            p.setSummaryProvider {
                f.getString(if (Undertow.token.isEmpty()) R.string.drift_undertow_token_unset else R.string.drift_undertow_token_set)
            }
        }
        f.findPreference<Preference>("undertow_test")?.setOnPreferenceClickListener { p ->
            p.summary = f.getString(R.string.drift_undertow_testing)
            com.eddyizm.tempus.helper.DriftIo.run {
                val err = Undertow.check()
                if (f.isAdded) f.requireActivity().runOnUiThread {
                    p.summary = if (err == null) f.getString(R.string.drift_undertow_connected) else f.getString(R.string.drift_undertow_no_answer, err)
                }
            }
            true
        }
        f.findPreference<Preference>("undertow_panel")?.setOnPreferenceClickListener {
            try {
                f.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(Undertow.panelUrl())))
            } catch (e: Exception) {
                Toast.makeText(f.requireContext(), f.getString(R.string.drift_no_browser), Toast.LENGTH_SHORT).show()
            }
            true
        }
    }
}
