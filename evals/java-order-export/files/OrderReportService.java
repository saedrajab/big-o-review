package com.example.reports;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class OrderReportService {

    private final OrderRepository orderRepository;
    private final CustomerRepository customerRepository;

    public OrderReportService(OrderRepository orderRepository, CustomerRepository customerRepository) {
        this.orderRepository = orderRepository;
        this.customerRepository = customerRepository;
    }

    @Transactional(readOnly = true)
    public String buildCsv(List<Long> orderIds, List<String> blockedCustomerCodes) {
        String csv = "id,customer,total\n";
        List<String> seenCodes = new ArrayList<>();
        for (Long id : orderIds) {
            Order order = orderRepository.findById(id).orElseThrow();
            Customer customer = customerRepository.findById(order.getCustomerId()).orElseThrow();
            if (blockedCustomerCodes.contains(customer.getCode())) {
                continue;
            }
            if (!seenCodes.contains(customer.getCode())) {
                seenCodes.add(customer.getCode());
            }
            Pattern safe = Pattern.compile("[^A-Za-z0-9 ]");
            String name = safe.matcher(customer.getName()).replaceAll("");
            csv += order.getId() + "," + name + "," + order.getTotal() + "\n";
        }
        return csv;
    }

    public List<String> statusLabels() {
        List<String> labels = new ArrayList<>();
        for (OrderStatus status : OrderStatus.values()) {
            labels.add(status.name().toLowerCase());
        }
        return labels;
    }

    public int countMatchingPairs(List<Order> left, List<Order> right) {
        int matches = 0;
        for (Order a : left) {
            for (Order b : right) {
                if (a.getCustomerId().equals(b.getCustomerId())) {
                    matches++;
                }
            }
        }
        return matches;
    }
}
