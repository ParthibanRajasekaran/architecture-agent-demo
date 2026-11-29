package com.example.orders.presentation;

import com.example.orders.application.CreateOrderCommand;
import com.example.orders.application.CreateOrderService;
import com.example.orders.domain.Order;

import java.util.Map;

/**
 * Repaired attempt (scripted for the demo). The controller only translates HTTP to
 * a use case call and back. Validation lives in the domain and use case, so every
 * caller gets it. Complies with ADR-007.
 */
public class OrderController {

    private final CreateOrderService createOrder;

    public OrderController(CreateOrderService createOrder) {
        this.createOrder = createOrder;
    }

    public HttpResponse createOrder(CreateOrderRequest request) {
        try {
            Order order = createOrder.create(new CreateOrderCommand(request.customerId(),
                    request.lines() == null ? java.util.List.of() : request.lines().stream()
                            .map(l -> new CreateOrderCommand.Line(l.sku(), l.quantity(), l.unitPriceCents()))
                            .toList()));
            return new HttpResponse(201, Map.of(
                    "orderId", order.id(),
                    "totalCents", Long.toString(order.totalCents())));
        } catch (IllegalArgumentException invalid) {
            return new HttpResponse(400, Map.of("error", invalid.getMessage()));
        }
    }
}
