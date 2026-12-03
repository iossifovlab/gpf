import { Component, Input, ChangeDetectionStrategy } from '@angular/core';

@Component({
  selector: 'gpf-pheno-tool-genotype-block',
  templateUrl: './pheno-tool-genotype-block.component.html',
  styleUrls: ['./pheno-tool-genotype-block.component.css'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class PhenoToolGenotypeBlockComponent {
  @Input() public variantTypes: Set<string> = new Set();
  @Input() public hasDenovo = false;
}
