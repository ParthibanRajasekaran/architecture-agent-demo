package com.example.orders.domain;

/** One product line on an order. */
public record OrderLine(String sku, int quantity, long unitPriceCents) {

    public OrderLine {
        if (sku == null || sku.isBlank()) {
            throw new IllegalArgumentException("sku is required");
        }
        if (quantity <= 0) {
            throw new IllegalArgumentException("quantity must be positive");
        }
        if (unitPriceCents < 0) {
            throw new IllegalArgumentException("unitPriceCents must not be negative");
        }
    }

    public long subtotalCents() {
        return unitPriceCents * quantity;
    }
}
