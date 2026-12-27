package com.example.orders.application;

import com.example.orders.domain.Order;
import com.example.orders.domain.OrderLine;

import java.util.UUID;

/** Application use case. The one place where order creation rules live. */
public class CreateOrderService {

    private final OrderRepository orders;

    public CreateOrderService(OrderRepository orders) {
        this.orders = orders;
    }

    public Order create(CreateOrderCommand command) {
        Order order = new Order(UUID.randomUUID().toString(), command.customerId(),
                command.lines().stream()
                        .map(l -> new OrderLine(l.sku(), l.quantity(), l.unitPriceCents()))
                        .toList());
        return orders.save(order);
    }
}
