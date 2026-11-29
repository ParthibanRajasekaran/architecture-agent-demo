package com.example.orders.application;

import com.example.orders.domain.Order;

import java.util.Optional;

/**
 * Port owned by the application layer. Infrastructure implements it;
 * presentation never sees it directly (see architecture/ADR-007.md).
 */
public interface OrderRepository {

    Order save(Order order);

    Optional<Order> findById(String id);
}
