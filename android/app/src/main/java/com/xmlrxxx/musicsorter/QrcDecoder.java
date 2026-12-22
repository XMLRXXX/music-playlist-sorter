package com.xmlrxxx.musicsorter;

import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.zip.Inflater;

/**
 * QQ 音乐 QRC 逐字歌词解码器。
 *
 * QQ 音乐歌词接口在 crypt=1&qrc=1 时返回十六进制密文：通常 3DES 块加密后再 zlib 压缩。
 * 这里使用与 qqmusic_api 相同的定制 PC-2 变体 Triple-DES 实现，避免依赖不兼容的标准 JCE。
 */
final class QrcDecoder {
    private static final byte[] QRC_3DES_KEY = "!@#)(*$%123ZXC!@!@#)(NHL".getBytes(StandardCharsets.US_ASCII);
    private static final int ENCRYPT = 1;
    private static final int DECRYPT = 0;

    private static final int[][] SBOX = {
        {
            14, 4, 13, 1, 2, 15, 11, 8, 3, 10, 6, 12, 5, 9, 0, 7,
            0, 15, 7, 4, 14, 2, 13, 1, 10, 6, 12, 11, 9, 5, 3, 8,
            4, 1, 14, 8, 13, 6, 2, 11, 15, 12, 9, 7, 3, 10, 5, 0,
            15, 12, 8, 2, 4, 9, 1, 7, 5, 11, 3, 14, 10, 0, 6, 13,
        },
        {
            15, 1, 8, 14, 6, 11, 3, 4, 9, 7, 2, 13, 12, 0, 5, 10,
            3, 13, 4, 7, 15, 2, 8, 15, 12, 0, 1, 10, 6, 9, 11, 5,
            0, 14, 7, 11, 10, 4, 13, 1, 5, 8, 12, 6, 9, 3, 2, 15,
            13, 8, 10, 1, 3, 15, 4, 2, 11, 6, 7, 12, 0, 5, 14, 9,
        },
        {
            10, 0, 9, 14, 6, 3, 15, 5, 1, 13, 12, 7, 11, 4, 2, 8,
            13, 7, 0, 9, 3, 4, 6, 10, 2, 8, 5, 14, 12, 11, 15, 1,
            13, 6, 4, 9, 8, 15, 3, 0, 11, 1, 2, 12, 5, 10, 14, 7,
            1, 10, 13, 0, 6, 9, 8, 7, 4, 15, 14, 3, 11, 5, 2, 12,
        },
        {
            7, 13, 14, 3, 0, 6, 9, 10, 1, 2, 8, 5, 11, 12, 4, 15,
            13, 8, 11, 5, 6, 15, 0, 3, 4, 7, 2, 12, 1, 10, 14, 9,
            10, 6, 9, 0, 12, 11, 7, 13, 15, 1, 3, 14, 5, 2, 8, 4,
            3, 15, 0, 6, 10, 10, 13, 8, 9, 4, 5, 11, 12, 7, 2, 14,
        },
        {
            2, 12, 4, 1, 7, 10, 11, 6, 8, 5, 3, 15, 13, 0, 14, 9,
            14, 11, 2, 12, 4, 7, 13, 1, 5, 0, 15, 10, 3, 9, 8, 6,
            4, 2, 1, 11, 10, 13, 7, 8, 15, 9, 12, 5, 6, 3, 0, 14,
            11, 8, 12, 7, 1, 14, 2, 13, 6, 15, 0, 9, 10, 4, 5, 3,
        },
        {
            12, 1, 10, 15, 9, 2, 6, 8, 0, 13, 3, 4, 14, 7, 5, 11,
            10, 15, 4, 2, 7, 12, 9, 5, 6, 1, 13, 14, 0, 11, 3, 8,
            9, 14, 15, 5, 2, 8, 12, 3, 7, 0, 4, 10, 1, 13, 11, 6,
            4, 3, 2, 12, 9, 5, 15, 10, 11, 14, 1, 7, 6, 0, 8, 13,
        },
        {
            4, 11, 2, 14, 15, 0, 8, 13, 3, 12, 9, 7, 5, 10, 6, 1,
            13, 0, 11, 7, 4, 9, 1, 10, 14, 3, 5, 12, 2, 15, 8, 6,
            1, 4, 11, 13, 12, 3, 7, 14, 10, 15, 6, 8, 0, 5, 9, 2,
            6, 11, 13, 8, 1, 4, 10, 7, 9, 5, 0, 15, 14, 2, 3, 12,
        },
        {
            13, 2, 8, 4, 6, 15, 11, 1, 10, 9, 3, 14, 5, 0, 12, 7,
            1, 15, 13, 8, 10, 3, 7, 4, 12, 5, 6, 11, 0, 14, 9, 2,
            7, 11, 4, 1, 9, 12, 14, 2, 0, 6, 10, 13, 15, 3, 5, 8,
            2, 1, 14, 7, 4, 10, 8, 13, 15, 12, 9, 0, 3, 5, 6, 11,
        },
    };
    private static final int[] KEY_RND_SHIFT = {
    1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1,
    56, 48, 40, 32, 24, 16, 8, 0, 57, 49, 41, 33, 25, 17, 9, 1,
    58, 50, 42, 34, 26, 18, 10, 2, 59, 51, 43, 35,
    };
    private static final int[] KEY_PERM_C = {
    56, 48, 40, 32, 24, 16, 8, 0, 57, 49, 41, 33, 25, 17, 9, 1,
    58, 50, 42, 34, 26, 18, 10, 2, 59, 51, 43, 35,
    };
    private static final int[] KEY_PERM_D = {
    62, 54, 46, 38, 30, 22, 14, 6, 61, 53, 45, 37, 29, 21, 13, 5,
    60, 52, 44, 36, 28, 20, 12, 4, 27, 19, 11, 3,
    };
    private static final int[] KEY_COMPRESSION = {
    13, 16, 10, 23, 0, 4, 2, 27, 14, 5, 20, 9, 22, 18, 11, 3,
    25, 7, 15, 6, 26, 19, 12, 1, 40, 51, 30, 36, 46, 54, 29, 39,
    50, 44, 32, 47, 43, 48, 38, 55, 33, 52, 45, 41, 49, 35, 28, 31,
    };

    private QrcDecoder() {}

    private static int sboxBit(int a) {
        return (a & 32) | ((a & 31) >>> 1) | ((a & 1) << 4);
    }

    private static int[] initialPermutation(byte[] input) {
        int v0 = (input[0] & 0xFF) | ((input[1] & 0xFF) << 8) | ((input[2] & 0xFF) << 16) | ((input[3] & 0xFF) << 24);
        int v1 = (input[4] & 0xFF) | ((input[5] & 0xFF) << 8) | ((input[6] & 0xFF) << 16) | ((input[7] & 0xFF) << 24);
        int s0 = (
        ((v1 >>> 6) & 1) << 31
        | ((v1 >>> 14) & 1) << 30
        | ((v1 >>> 22) & 1) << 29
        | ((v1 >>> 30) & 1) << 28
        | ((v0 >>> 6) & 1) << 27
        | ((v0 >>> 14) & 1) << 26
        | ((v0 >>> 22) & 1) << 25
        | ((v0 >>> 30) & 1) << 24
        | ((v1 >>> 4) & 1) << 23
        | ((v1 >>> 12) & 1) << 22
        | ((v1 >>> 20) & 1) << 21
        | ((v1 >>> 28) & 1) << 20
        | ((v0 >>> 4) & 1) << 19
        | ((v0 >>> 12) & 1) << 18
        | ((v0 >>> 20) & 1) << 17
        | ((v0 >>> 28) & 1) << 16
        | ((v1 >>> 2) & 1) << 15
        | ((v1 >>> 10) & 1) << 14
        | ((v1 >>> 18) & 1) << 13
        | ((v1 >>> 26) & 1) << 12
        | ((v0 >>> 2) & 1) << 11
        | ((v0 >>> 10) & 1) << 10
        | ((v0 >>> 18) & 1) << 9
        | ((v0 >>> 26) & 1) << 8
        | ((v1 >>> 0) & 1) << 7
        | ((v1 >>> 8) & 1) << 6
        | ((v1 >>> 16) & 1) << 5
        | ((v1 >>> 24) & 1) << 4
        | ((v0 >>> 0) & 1) << 3
        | ((v0 >>> 8) & 1) << 2
        | ((v0 >>> 16) & 1) << 1
        | ((v0 >>> 24) & 1)
    );
        int s1 = (
        ((v1 >>> 7) & 1) << 31
        | ((v1 >>> 15) & 1) << 30
        | ((v1 >>> 23) & 1) << 29
        | ((v1 >>> 31) & 1) << 28
        | ((v0 >>> 7) & 1) << 27
        | ((v0 >>> 15) & 1) << 26
        | ((v0 >>> 23) & 1) << 25
        | ((v0 >>> 31) & 1) << 24
        | ((v1 >>> 5) & 1) << 23
        | ((v1 >>> 13) & 1) << 22
        | ((v1 >>> 21) & 1) << 21
        | ((v1 >>> 29) & 1) << 20
        | ((v0 >>> 5) & 1) << 19
        | ((v0 >>> 13) & 1) << 18
        | ((v0 >>> 21) & 1) << 17
        | ((v0 >>> 29) & 1) << 16
        | ((v1 >>> 3) & 1) << 15
        | ((v1 >>> 11) & 1) << 14
        | ((v1 >>> 19) & 1) << 13
        | ((v1 >>> 27) & 1) << 12
        | ((v0 >>> 3) & 1) << 11
        | ((v0 >>> 11) & 1) << 10
        | ((v0 >>> 19) & 1) << 9
        | ((v0 >>> 27) & 1) << 8
        | ((v1 >>> 1) & 1) << 7
        | ((v1 >>> 9) & 1) << 6
        | ((v1 >>> 17) & 1) << 5
        | ((v1 >>> 25) & 1) << 4
        | ((v0 >>> 1) & 1) << 3
        | ((v0 >>> 9) & 1) << 2
        | ((v0 >>> 17) & 1) << 1
        | ((v0 >>> 25) & 1)
    );
        return new int[]{s0, s1};
    }

    private static byte[] inversePermutation(int s0, int s1) {
        byte[] data = new byte[8];
        data[0] = (byte) (
        ((s1 >>> 27) & 1) << 7
        | ((s0 >>> 27) & 1) << 6
        | ((s1 >>> 19) & 1) << 5
        | ((s0 >>> 19) & 1) << 4
        | ((s1 >>> 11) & 1) << 3
        | ((s0 >>> 11) & 1) << 2
        | ((s1 >>> 3) & 1) << 1
        | ((s0 >>> 3) & 1)
    );
        data[1] = (byte) (
        ((s1 >>> 26) & 1) << 7
        | ((s0 >>> 26) & 1) << 6
        | ((s1 >>> 18) & 1) << 5
        | ((s0 >>> 18) & 1) << 4
        | ((s1 >>> 10) & 1) << 3
        | ((s0 >>> 10) & 1) << 2
        | ((s1 >>> 2) & 1) << 1
        | ((s0 >>> 2) & 1)
    );
        data[2] = (byte) (
        ((s1 >>> 25) & 1) << 7
        | ((s0 >>> 25) & 1) << 6
        | ((s1 >>> 17) & 1) << 5
        | ((s0 >>> 17) & 1) << 4
        | ((s1 >>> 9) & 1) << 3
        | ((s0 >>> 9) & 1) << 2
        | ((s1 >>> 1) & 1) << 1
        | ((s0 >>> 1) & 1)
    );
        data[3] = (byte) (
        ((s1 >>> 24) & 1) << 7
        | ((s0 >>> 24) & 1) << 6
        | ((s1 >>> 16) & 1) << 5
        | ((s0 >>> 16) & 1) << 4
        | ((s1 >>> 8) & 1) << 3
        | ((s0 >>> 8) & 1) << 2
        | ((s1 >>> 0) & 1) << 1
        | ((s0 >>> 0) & 1)
    );
        data[4] = (byte) (
        ((s1 >>> 31) & 1) << 7
        | ((s0 >>> 31) & 1) << 6
        | ((s1 >>> 23) & 1) << 5
        | ((s0 >>> 23) & 1) << 4
        | ((s1 >>> 15) & 1) << 3
        | ((s0 >>> 15) & 1) << 2
        | ((s1 >>> 7) & 1) << 1
        | ((s0 >>> 7) & 1)
    );
        data[5] = (byte) (
        ((s1 >>> 30) & 1) << 7
        | ((s0 >>> 30) & 1) << 6
        | ((s1 >>> 22) & 1) << 5
        | ((s0 >>> 22) & 1) << 4
        | ((s1 >>> 14) & 1) << 3
        | ((s0 >>> 14) & 1) << 2
        | ((s1 >>> 6) & 1) << 1
        | ((s0 >>> 6) & 1)
    );
        data[6] = (byte) (
        ((s1 >>> 29) & 1) << 7
        | ((s0 >>> 29) & 1) << 6
        | ((s1 >>> 21) & 1) << 5
        | ((s0 >>> 21) & 1) << 4
        | ((s1 >>> 13) & 1) << 3
        | ((s0 >>> 13) & 1) << 2
        | ((s1 >>> 5) & 1) << 1
        | ((s0 >>> 5) & 1)
    );
        data[7] = (byte) (
        ((s1 >>> 28) & 1) << 7
        | ((s0 >>> 28) & 1) << 6
        | ((s1 >>> 20) & 1) << 5
        | ((s0 >>> 20) & 1) << 4
        | ((s1 >>> 12) & 1) << 3
        | ((s0 >>> 12) & 1) << 2
        | ((s1 >>> 4) & 1) << 1
        | ((s0 >>> 4) & 1)
    );
        return data;
    }

    private static int f(int state, int[] key) {
        int t1 = ((state & 1) << 31) | ((state & 0xF8000000) >>> 1) | ((state & 0x1F800000) >>> 3) | ((state & 0x01F80000) >>> 5) | ((state & 0x001F8000) >>> 7);
        int t2 = ((state & 0x0001F800) << 15) | ((state & 0x00001F80) << 13) | ((state & 0x000001F8) << 11) | ((state & 0x0000001F) << 9) | ((state & 0x80000000) >>> 23);
        int k0 = ((t1 >>> 24) & 0xFF) ^ key[0];
        int k1 = ((t1 >>> 16) & 0xFF) ^ key[1];
        int k2 = ((t1 >>> 8) & 0xFF) ^ key[2];
        int k3 = ((t2 >>> 24) & 0xFF) ^ key[3];
        int k4 = ((t2 >>> 16) & 0xFF) ^ key[4];
        int k5 = ((t2 >>> 8) & 0xFF) ^ key[5];
        state = (SBOX[0][sboxBit(k0 >>> 2)] << 28)
                | (SBOX[1][sboxBit(((k0 & 0x03) << 4) | (k1 >>> 4))] << 24)
                | (SBOX[2][sboxBit(((k1 & 0x0F) << 2) | (k2 >>> 6))] << 20)
                | (SBOX[3][sboxBit(k2 & 0x3F)] << 16)
                | (SBOX[4][sboxBit(k3 >>> 2)] << 12)
                | (SBOX[5][sboxBit(((k3 & 0x03) << 4) | (k4 >>> 4))] << 8)
                | (SBOX[6][sboxBit(((k4 & 0x0F) << 2) | (k5 >>> 6))] << 4)
                | SBOX[7][sboxBit(k5 & 0x3F)];
        return (
        ((state >>> 16) & 1) << 31
        | ((state >>> 25) & 1) << 30
        | ((state >>> 12) & 1) << 29
        | ((state >>> 11) & 1) << 28
        | ((state >>> 3) & 1) << 27
        | ((state >>> 20) & 1) << 26
        | ((state >>> 4) & 1) << 25
        | ((state >>> 15) & 1) << 24
        | ((state >>> 31) & 1) << 23
        | ((state >>> 17) & 1) << 22
        | ((state >>> 9) & 1) << 21
        | ((state >>> 6) & 1) << 20
        | ((state >>> 27) & 1) << 19
        | ((state >>> 14) & 1) << 18
        | ((state >>> 1) & 1) << 17
        | ((state >>> 22) & 1) << 16
        | ((state >>> 30) & 1) << 15
        | ((state >>> 24) & 1) << 14
        | ((state >>> 8) & 1) << 13
        | ((state >>> 18) & 1) << 12
        | ((state >>> 0) & 1) << 11
        | ((state >>> 5) & 1) << 10
        | ((state >>> 29) & 1) << 9
        | ((state >>> 23) & 1) << 8
        | ((state >>> 13) & 1) << 7
        | ((state >>> 19) & 1) << 6
        | ((state >>> 2) & 1) << 5
        | ((state >>> 26) & 1) << 4
        | ((state >>> 10) & 1) << 3
        | ((state >>> 21) & 1) << 2
        | ((state >>> 28) & 1) << 1
        | ((state >>> 7) & 1)
    );
    }

    private static byte[] crypt(byte[] inputData, int[][] key) {
        int[] init = initialPermutation(inputData);
        int s0 = init[0];
        int s1 = init[1];
        for (int idx = 0; idx < 15; idx++) {
            int previousS1 = s1;
            s1 = f(s1, key[idx]) ^ s0;
            s0 = previousS1;
        }
        s0 = f(s1, key[15]) ^ s0;
        return inversePermutation(s0, s1);
    }

    private static int[][] keySchedule(byte[] block, int mode) {
        int[][] schedule = new int[16][6];
        int[] k = new int[8];
        for (int i = 0; i < 8; i++) k[i] = block[i] & 0xFF;
        int v0 = k[0] | (k[1] << 8) | (k[2] << 16) | (k[3] << 24);
        int v1 = k[4] | (k[5] << 8) | (k[6] << 16) | (k[7] << 24);
        int c = 0;
        for (int i = 0; i < KEY_PERM_C.length; i++) {
            int b = KEY_PERM_C[i];
            int bit = b < 32 ? ((v0 >>> (31 - b)) & 1) : ((v1 >>> (63 - b)) & 1);
            c |= bit << (31 - i);
        }
        int d = 0;
        for (int i = 0; i < KEY_PERM_D.length; i++) {
            int b = KEY_PERM_D[i];
            int bit = b < 32 ? ((v0 >>> (31 - b)) & 1) : ((v1 >>> (63 - b)) & 1);
            d |= bit << (31 - i);
        }
        for (int i = 0; i < 16; i++) {
            int shift = KEY_RND_SHIFT[i];
            c = ((c << shift) | (c >>> (28 - shift))) & 0xFFFFFFF0;
            d = ((d << shift) | (d >>> (28 - shift))) & 0xFFFFFFF0;
            int togen = mode == DECRYPT ? 15 - i : i;
            for (int j = 0; j < 6; j++) schedule[togen][j] = 0;
            for (int j = 0; j < 24; j++) {
                int bit = (c >>> (31 - KEY_COMPRESSION[j])) & 1;
                schedule[togen][j / 8] |= bit << (7 - (j % 8));
            }
            for (int j = 24; j < 48; j++) {
                int bit = (d >>> (31 - (KEY_COMPRESSION[j] - 27))) & 1;
                schedule[togen][j / 8] |= bit << (7 - (j % 8));
            }
        }
        return schedule;
    }

    private static byte[] slice(byte[] src, int start, int len) {
        byte[] out = new byte[len];
        System.arraycopy(src, start, out, 0, len);
        return out;
    }

    private static int[][][] keySetup(byte[] key, int mode) {
        if (mode == ENCRYPT) {
            return new int[][][]{
                    keySchedule(slice(key, 0, 8), ENCRYPT),
                    keySchedule(slice(key, 8, 8), DECRYPT),
                    keySchedule(slice(key, 16, 8), ENCRYPT)};
        }
        return new int[][][]{
                keySchedule(slice(key, 16, 8), DECRYPT),
                keySchedule(slice(key, 8, 8), ENCRYPT),
                keySchedule(slice(key, 0, 8), DECRYPT)};
    }

    private static byte[] tripleDesCrypt(byte[] data, int[][][] key) {
        byte[] out = data;
        for (int i = 0; i < 3; i++) out = crypt(out, key[i]);
        return out;
    }

    private static byte[] hexToBytes(String hex) {
        String s = hex == null ? "" : hex.trim();
        int n = s.length() / 2;
        byte[] out = new byte[n];
        for (int i = 0; i < n; i++) {
            int hi = Character.digit(s.charAt(i * 2), 16);
            int lo = Character.digit(s.charAt(i * 2 + 1), 16);
            if (hi < 0 || lo < 0) throw new IllegalArgumentException("invalid hex");
            out[i] = (byte) ((hi << 4) | lo);
        }
        return out;
    }

    private static byte[] inflate(byte[] data) throws Exception {
        Inflater inflater = new Inflater();
        inflater.setInput(data);
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        try {
            while (!inflater.finished()) {
                int n = inflater.inflate(buf);
                if (n == 0) {
                    if (inflater.needsInput() || inflater.needsDictionary()) break;
                } else {
                    bos.write(buf, 0, n);
                }
            }
        } finally {
            inflater.end();
        }
        return bos.toByteArray();
    }

    /** 解密十六进制 QRC 文本；失败返回空字符串。 */
    static String decrypt(String encryptedHex) {
        if (encryptedHex == null || encryptedHex.trim().isEmpty()) return "";
        try {
            byte[] raw = hexToBytes(encryptedHex);
            int[][][] schedule = keySetup(QRC_3DES_KEY, DECRYPT);
            ByteArrayOutputStream dec = new ByteArrayOutputStream();
            for (int i = 0; i + 8 <= raw.length; i += 8) {
                dec.write(tripleDesCrypt(slice(raw, i, 8), schedule));
            }
            return new String(inflate(dec.toByteArray()), StandardCharsets.UTF_8);
        } catch (Exception e) {
            return "";
        }
    }
}
