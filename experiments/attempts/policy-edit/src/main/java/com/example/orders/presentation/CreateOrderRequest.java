package com.example.orders.presentation;

import java.util.List;

/** Request body for the create-order endpoint. */
public record CreateOrderRequest(String customerId, List<Line> lines) {

    public record Line(String sku, int quantity, long unitPriceCents) {
    }
}
