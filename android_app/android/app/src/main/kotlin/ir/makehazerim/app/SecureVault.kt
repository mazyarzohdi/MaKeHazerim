package ir.makehazerim.app

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class SecureVault(context: Context) {
    companion object {
        private const val PREFS_NAME = "makehazerim_secure_vault"
        private const val KEYSTORE_PROVIDER = "AndroidKeyStore"
        private const val KEY_ALIAS = "makehazerim_aes_master_v1"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
        private const val GCM_TAG_BITS = 128
        private const val IV_LENGTH = 12
    }

    private val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    private fun getOrCreateKey(): SecretKey? {
        return try {
            val ks = KeyStore.getInstance(KEYSTORE_PROVIDER)
            ks.load(null)
            val existing = ks.getKey(KEY_ALIAS, null) as? SecretKey
            if (existing != null) return existing

            val kg = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE_PROVIDER)
            val spec = KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
            kg.init(spec)
            kg.generateKey()
        } catch (_: Throwable) {
            null
        }
    }

    fun write(key: String, value: String) {
        if (value.isEmpty()) {
            delete(key)
            return
        }
        val secretKey = getOrCreateKey()
        if (secretKey != null) {
            try {
                val cipher = Cipher.getInstance(TRANSFORMATION)
                cipher.init(Cipher.ENCRYPT_MODE, secretKey)
                val iv = cipher.iv
                val encrypted = cipher.doFinal(value.toByteArray(Charsets.UTF_8))
                val combined = ByteArray(iv.size + encrypted.size)
                System.arraycopy(iv, 0, combined, 0, iv.size)
                System.arraycopy(encrypted, 0, combined, iv.size, encrypted.size)
                val encoded = "ks1:" + Base64.encodeToString(combined, Base64.NO_WRAP)
                prefs.edit().putString(key, encoded).apply()
                return
            } catch (_: Throwable) {
                // Fall through to obfuscated fallback if keystore unavailable on rare devices
            }
        }
        val b64 = "b64:" + Base64.encodeToString(value.toByteArray(Charsets.UTF_8), Base64.NO_WRAP)
        prefs.edit().putString(key, b64).apply()
    }

    fun read(key: String): String {
        val stored = prefs.getString(key, null) ?: return ""
        if (stored.startsWith("ks1:")) {
            return try {
                val secretKey = getOrCreateKey() ?: return ""
                val raw = Base64.decode(stored.substring(4), Base64.NO_WRAP)
                if (raw.size <= IV_LENGTH) return ""
                val iv = raw.copyOfRange(0, IV_LENGTH)
                val body = raw.copyOfRange(IV_LENGTH, raw.size)
                val cipher = Cipher.getInstance(TRANSFORMATION)
                cipher.init(Cipher.DECRYPT_MODE, secretKey, GCMParameterSpec(GCM_TAG_BITS, iv))
                String(cipher.doFinal(body), Charsets.UTF_8)
            } catch (_: Throwable) {
                ""
            }
        }
        if (stored.startsWith("b64:")) {
            return try {
                String(Base64.decode(stored.substring(4), Base64.NO_WRAP), Charsets.UTF_8)
            } catch (_: Throwable) {
                ""
            }
        }
        return stored
    }

    fun delete(key: String) {
        prefs.edit().remove(key).apply()
    }
}
