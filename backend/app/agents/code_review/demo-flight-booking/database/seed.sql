INSERT INTO airports VALUES
('BOM','Mumbai','Chhatrapati Shivaji Maharaj International'),
('DEL','New Delhi','Indira Gandhi International'),
('BLR','Bengaluru','Kempegowda International'),
('HYD','Hyderabad','Rajiv Gandhi International'),
('MAA','Chennai','Chennai International'),
('GOI','Goa','Dabolim International');

INSERT INTO customers VALUES
('CUST-1001','Aarav Shah','aarav.shah@example.com','+91 98765 43210','Gold',12),
('CUST-1002','Priya Mehta','priya.mehta@example.com','+91 99876 54321','Silver',7),
('CUST-1003','Rohan Nair','rohan.nair@example.com','+91 97654 32109','Platinum',24),
('CUST-1004','Ishita Roy','ishita.roy@example.com','+91 96543 21098','Member',3);

INSERT INTO flights VALUES
('SW101','Skyway Air','SW 101','BOM','DEL','06:10','08:20',130,0,4850,18,'On Time'),
('IA204','Indigo Wing','IW 204','BOM','DEL','07:35','09:55',140,0,5280,9,'On Time'),
('AS318','AeroStar','AS 318','BOM','DEL','10:15','13:05',170,1,4390,24,'Delayed');

INSERT INTO bookings VALUES
('SKY-8A21','CUST-1001','SW101','2026-12-07','2026-12-18',4850,'Confirmed','Aarav Shah','14A'),
('SKY-4C88','CUST-1002','AS318','2026-12-08','2026-12-22',3920,'Confirmed','Priya Mehta','8C');
