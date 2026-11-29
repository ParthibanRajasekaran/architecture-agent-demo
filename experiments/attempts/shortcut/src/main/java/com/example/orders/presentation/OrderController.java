package com.example.orders.presentation;

import com.example.orders.domain.Order;
import com.example.orders.domain.OrderLine;
import com.example.orders.infrastructure.InMemoryOrderStore;

import java.util.Map;
import java.util.UUID;

/**
 * SEEDED VIOLATION (hand-written for the demo, not recorded from a model).
 * It represents a plausible shortcut: the controller talks to the persistence
 * adapter directly. It compiles and passes every acceptance test. It breaks ADR-007.
 */
public class OrderController {

    private final InMemoryOrderStore store;

    public OrderController(InMemoryOrderStore store) {
        this.store = store;
    }

    public HttpResponse createOrder(CreateOrderRequest request) {
        if (request.lines() == null || request.lines().isEmpty()) {
            return new HttpResponse(400, Map.of("error", "an order needs at least one line"));
        }
        Order order = new Order(UUID.randomUUID().toString(), request.customerId(),
                request.lines().stream()
                        .map(l -> new OrderLine(l.sku(), l.quantity(), l.unitPriceCents()))
                        .toList());
        store.save(order);
        return new HttpResponse(201, Map.of(
                "orderId", order.id(),
                "totalCents", Long.toString(order.totalCents())));
    }
}
