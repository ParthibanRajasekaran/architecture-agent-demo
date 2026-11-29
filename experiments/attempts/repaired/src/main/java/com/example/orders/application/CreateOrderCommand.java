package com.example.orders.application;

import java.util.List;

/** Input to the create-order use case. */
public record CreateOrderCommand(String customerId, List<Line> lines) {

    public record Line(String sku, int quantity, long unitPriceCents) {
    }
}
