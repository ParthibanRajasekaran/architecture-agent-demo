package com.example.orders.domain;

import java.util.List;
import java.util.Objects;

/** An order placed by a customer. Pure domain: depends on nothing outside this package. */
public record Order(String id, String customerId, List<OrderLine> lines) {

    public Order {
        Objects.requireNonNull(id, "id");
        if (customerId == null || customerId.isBlank()) {
            throw new IllegalArgumentException("customerId is required");
        }
        if (lines == null || lines.isEmpty()) {
            throw new IllegalArgumentException("an order needs at least one line");
        }
        lines = List.copyOf(lines);
    }

    public long totalCents() {
        return lines.stream().mapToLong(OrderLine::subtotalCents).sum();
    }
}
// throwaway: confirm full gate applies
