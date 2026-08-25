package javaengine;

import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class Main {

    private static final ExecutorService EXECUTOR = Executors.newCachedThreadPool();

    public static void main(String[] args) throws IOException {
        int port = 5070;
        HttpServer server = null;
        try {
            server = HttpServer.create(new InetSocketAddress(port), 0);
        } catch (java.net.BindException e) {
            port = 5060;
            try {
                server = HttpServer.create(new InetSocketAddress(port), 0);
                System.out.println("[NOTE] Port 5070 occupied. Running engine on fallback port http://localhost:" + port + "/");
            } catch (java.net.BindException e2) {
                port = 5050;
                server = HttpServer.create(new InetSocketAddress(port), 0);
                System.out.println("[NOTE] Running engine on fallback port http://localhost:" + port + "/");
            }
        }
        server.createContext("/", new AppHandler());
        server.setExecutor(EXECUTOR);
        server.start();
        System.out.println("Zoho Unified Java Replicator engine running at http://localhost:" + port + "/");
    }
}
