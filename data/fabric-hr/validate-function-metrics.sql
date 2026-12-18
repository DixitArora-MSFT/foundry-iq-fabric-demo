SELECT d.business_function,
 COUNT(DISTINCT e.employee_id) AS [Employee Count],
 COUNT(DISTINCT CASE WHEN e.employment_status = 'Active' THEN e.employee_id END) AS [Active Employees],
 COUNT(DISTINCT CASE WHEN r.risk_probability >= 0.6 THEN e.employee_id END) AS [High Risk Employees]
FROM employees e
JOIN positions p ON e.position_id = p.position_id
JOIN departments d ON p.department_id = d.department_id
LEFT JOIN attrition_risk_scores r ON e.employee_id = r.employee_id
GROUP BY d.business_function
