package dev.jacobcdsmith.scrappyoffice;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Plain-main regression tests for OfficeService's HTTP plumbing.
 * No test framework in this repo; run with:
 *   javac -cp <android.jar> -d /tmp/classes $(find src -name '*.java') \
 *         tests/OfficeServiceHttpTest.java
 *   java  -cp /tmp/classes:<android.jar> \
 *         dev.jacobcdsmith.scrappyoffice.OfficeServiceHttpTest
 * Exits non-zero on the first failure.
 */
public class OfficeServiceHttpTest {
    static void check(boolean ok, String name) {
        if (!ok) { System.out.println("FAIL: " + name); System.exit(1); }
        System.out.println("ok: " + name);
    }

    public static void main(String[] args) throws Exception {
        // 1) Multibyte UTF-8 body: Content-Length is a byte count.
        //    The old char-count read over-read/hung on exactly this.
        String json = "{\"note\":\"héllo — ✓ 𝄞 café\"}";
        byte[] bodyBytes = json.getBytes(StandardCharsets.UTF_8);
        check(bodyBytes.length > json.length(), "fixture is really multibyte");
        String head = "POST /act HTTP/1.1\r\nContent-Type: application/json\r\n"
                    + "Content-Length: " + bodyBytes.length + "\r\n\r\n";
        ByteArrayOutputStream raw = new ByteArrayOutputStream();
        raw.write(head.getBytes(StandardCharsets.UTF_8));
        raw.write(bodyBytes);
        InputStream in = new BufferedInputStream(new ByteArrayInputStream(raw.toByteArray()));
        check("POST /act HTTP/1.1".equals(OfficeService.readLine(in, 8192)), "request line");
        String h; int len = -1;
        while ((h = OfficeService.readLine(in, 8192)) != null && !h.isEmpty())
            if (h.toLowerCase().startsWith("content-length:"))
                len = Integer.parseInt(h.split(":")[1].trim());
        check(len == bodyBytes.length, "content-length parsed");
        String body = new String(OfficeService.readExactly(in, len), StandardCharsets.UTF_8);
        check(json.equals(body), "multibyte body round-trips byte-exact");
        check(in.read() == -1, "no bytes over-read past body");

        // 2) Short body is an error, not a silently truncated parse.
        boolean eof = false;
        try { OfficeService.readExactly(new ByteArrayInputStream(new byte[3]), 10); }
        catch (EOFException e) { eof = true; }
        check(eof, "short body throws EOFException");

        // 3) Oversized header line is capped.
        boolean capped = false;
        byte[] big = new byte[9000];
        java.util.Arrays.fill(big, (byte) 'x');
        try { OfficeService.readLine(new ByteArrayInputStream(big), 8192); }
        catch (IOException e) { capped = true; }
        check(capped, "oversized line rejected");

        // 4) Pool is bounded: workers + queue accepted, next is rejected
        //    explicitly (RejectedExecutionException -> 503 at accept time).
        ExecutorService pool = OfficeService.createHttpPool();
        CountDownLatch release = new CountDownLatch(1);
        AtomicInteger ran = new AtomicInteger();
        Runnable block = () -> {
            try { release.await(10, TimeUnit.SECONDS); } catch (InterruptedException ignored) {}
            ran.incrementAndGet();
        };
        int capacity = OfficeService.HTTP_WORKERS + OfficeService.HTTP_QUEUE;
        for (int i = 0; i < capacity; i++) pool.execute(block);
        boolean rejected = false;
        try { pool.execute(block); }
        catch (RejectedExecutionException e) { rejected = true; }
        check(rejected, "saturated pool rejects explicitly (capacity " + capacity + ")");
        release.countDown();
        pool.shutdown();
        check(pool.awaitTermination(10, TimeUnit.SECONDS), "pool drains after release");
        check(ran.get() == capacity, "all accepted tasks ran");

        System.out.println("ALL TESTS PASSED");
    }
}
