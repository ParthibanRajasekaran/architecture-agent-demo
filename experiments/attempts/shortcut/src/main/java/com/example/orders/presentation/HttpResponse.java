package com.example.orders.presentation;

import java.util.Map;

/** Minimal framework-free stand-in for an HTTP response. */
public record HttpResponse(int status, Map<String, String> body) {
}
